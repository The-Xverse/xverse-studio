/**
 * Typed read client for the developer-lane routes `/api/v1/dx/*` (platform 025 design.md §7.6, §7.11).
 *
 * The DX routes are installed by `xverse-studio-dx` only and are absent from the generated
 * `packages/contracts/*`; these hand-written types mirror the closed schema copies
 * `services/studio-api/src/xverse_studio_dx/schemas/debug-readiness.schema.json` (`DxSession`) and
 * `cli-output.schema.json#/$defs/dxStatus` (`DxStatus`). `tests/contract/test_dx_ui_types.py` (UI-10)
 * compares every property set below with the schema copy, so each object type is one flat exported
 * `type X = { ... };` block (nested objects are named types). The client only reads; session control
 * goes through Studio's existing run command route.
 */
import { ApiError } from "../../api/client";
import type { Data } from "../../api/types";

export type DxDigest = string;

// ---------------------------------------------------------------- session projection (xverse.dx-session/1.0)
export type DxSessionState =
  | "requested"
  | "preparing"
  | "ready"
  | "running"
  | "stopping"
  | "reconciling"
  | "unknown"
  | "stopped"
  | "failed";
export type DxStopReason =
  | null
  | "run-completed"
  | "user-stop"
  | "user-cancel"
  | "debugger-detached"
  | "attach-timeout"
  | "lease-expired"
  | "wall-timeout"
  | "startup-timeout"
  | "startup-failed"
  | "unexpected-exit"
  | "result-invalid"
  | "sdk-timeout"
  | "ownership-unknown";
export type DxCleanup = "not_started" | "in-progress" | "released" | "not-acquired" | "failed" | "unknown";

export type DxFirmwareSource = {
  commit: string | null;
  dirty: boolean | null;
  dirtyDiffDigest: DxDigest | null;
};
export type DxSessionFirmware = {
  admissionId: string;
  sha256: DxDigest;
  sizeBytes: number;
  source: DxFirmwareSource;
};
export type DxSessionHdk = {
  hdkId: string;
  version: string;
  manifestDigest: DxDigest;
  modelSha256: DxDigest;
  installationDigest: DxDigest;
};
export type DxSessionReadiness = {
  status: "pending" | "ready" | "failed" | "ended";
  reason: string | null;
};
export type DxDebugAttach = {
  transport: "unix";
  socketPath: string;
  workspaceKey: string;
};
export type DxSessionDebug = {
  requested: "none" | "attach-allowed";
  observed: "not-applicable" | "not-started" | "listening" | "attached" | "detached" | "closed";
  rejectedConnections: number;
  refusedMmioReads: number;
  mmioPolicy: "not-applicable" | "refuse" | "allow";
  attach: DxDebugAttach | null;
  cpuState: "not-observed";
  unsupportedPackets: number;
};
export type DxSessionLease = {
  budgetSeconds: number;
  remainingSeconds: number | null;
  attachTimeoutSeconds: number | null;
};
export type DxObservationWords = {
  verdictWord: number;
  irqCount: number;
  mailboxResult: number;
  stage: number;
};
export type DxSessionObservation = {
  status: "pending" | "observed" | "unavailable" | "integrity-invalid";
  phase: null | "after-run" | "at-stop";
  words: DxObservationWords | null;
  mmio: "not-read";
};
export type DxSessionAssessment = {
  firmwareVerdict: "not_assessed";
  caseAssessment: "not_assessed";
};
export type DxSessionEvidence = {
  sourceId: string | null;
  status: "pending" | "complete" | "incomplete";
  integrity: "valid" | "invalid" | "unavailable";
};
export type DxSession = {
  schemaVersion: "xverse.dx-session/1.0";
  runId: string;
  projectId: string;
  snapshotId: string;
  providerId: "renode.verilator.dev";
  lane: "developer";
  evidenceScope: "exploratory_developer";
  sessionKind: "run" | "debug";
  state: DxSessionState;
  ownerGeneration: string;
  firmware: DxSessionFirmware;
  hdk: DxSessionHdk;
  readiness: DxSessionReadiness;
  debug: DxSessionDebug;
  lease: DxSessionLease;
  stopReason: DxStopReason;
  cleanup: DxCleanup;
  observation: DxSessionObservation;
  assessment: DxSessionAssessment;
  evidence: DxSessionEvidence;
  reasonCodes: string[];
  limitations: string[];
  runtimeRootName: string;
};

// ---------------------------------------------------------------- developer lane status (xverse.dx-status/1.0)
export type DxQualification = "qualified" | "unqualified" | "unsupported";
export type DxStatusHdk = {
  hdkId: string;
  version: string;
  manifestDigest: DxDigest;
  modelSha256: DxDigest;
  modelUri: string;
  hdkUri: string;
};
export type DxStatusPolicy = {
  policyId: string;
  runEnabled: boolean;
  debugEnabled: boolean;
  maxVirtualDurationNs: number;
  maxWallTimeoutSeconds: number;
  maxLeaseSeconds: number;
  maxAttachTimeoutSeconds: number;
  maxElfBytes: number;
  allowMmioDebuggerReads: boolean;
  runtimeRootsKeep: number;
  bwrapPath: string;
};
export type DxStatusDevClaims = {
  used: number;
  remaining: number;
  maximum: 128;
};
export type DxStatusFirmwareStore = {
  entries: number;
  bytes: number;
  maxEntries: number;
  maxBytes: number;
  inboxFiles: number;
};
export type DxStatusPauseQualification = {
  breakpointHalt: DxQualification;
  instructionStep: DxQualification;
  pendingIrqHalt: DxQualification;
  stepWithPendingIrq: DxQualification;
};
export type DxStatusRuntimeRootRoots = {
  count: number;
  keep: number;
};
export type DxStatusRuntimeRoot = {
  name: string;
  createdAt: number;
  roots: DxStatusRuntimeRootRoots;
};
export type DxStatusLocalClient = {
  enabled: boolean;
  credentialDirectory: string | null;
  browserSignIn: boolean;
};
export type DxStatus = {
  schemaVersion: "xverse.dx-status/1.0";
  available: boolean;
  unavailableCode: string | null;
  installationDigest: DxDigest | null;
  implementationDigest: DxDigest | null;
  ownerGeneration: string | null;
  hdk: DxStatusHdk | null;
  policy: DxStatusPolicy | null;
  sandbox: "valid" | "missing" | "changed" | null;
  activeSessionRunId: string | null;
  devClaims: DxStatusDevClaims | null;
  formalClaims: number;
  firmwareStore: DxStatusFirmwareStore | null;
  pauseQualification: DxStatusPauseQualification | null;
  ownerState: "available" | "fenced" | null;
  ownerCode: string | null;
  formalDataRoot: "disposable" | "retained";
  localClient: DxStatusLocalClient;
  formalPriorClaimsAtLaunch: number;
  runtimeRoot: DxStatusRuntimeRoot | null;
  socketBase: string | null;
  strandedRuns: number;
};

// ---------------------------------------------------------------- reads
/** Remedy of a fenced developer owner (`debug-session.md` §7.7; same text as the backend's restart remedy). */
export const DX_RESTART_REMEDY = "Restart the launcher; a new runtime root is used.";
export const DX_PROVIDER_ID = "renode.verilator.dev";
export const DX_TERMINAL_STATES: readonly DxSessionState[] = ["stopped", "failed"];

async function dxGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`/api/v1/dx${path}`, {
    method: "GET",
    headers: { Accept: "application/json" },
    credentials: "same-origin",
    signal,
  });
  if (!response.ok) {
    let body: Data = {};
    try {
      body = await response.json();
    } catch {
      /* A transport error may carry no Problem body. */
    }
    throw new ApiError(response.status, body);
  }
  return (await response.json()) as T;
}

/** `GET /api/v1/dx/status` — developer lane, owner, root, claims, pause qualification, store. */
export function readDxStatus(signal?: AbortSignal): Promise<DxStatus> {
  return dxGet<DxStatus>("/status", signal);
}

/** `GET /api/v1/dx/runs/{runId}/session` — closed projection of one developer session. */
export function readDxSession(runId: string, signal?: AbortSignal): Promise<DxSession> {
  return dxGet<DxSession>(`/runs/${encodeURIComponent(runId)}/session`, signal);
}

/** A session is settled when it is terminal and its cleanup outcome is decided. */
export function dxSettled(session: Pick<DxSession, "state" | "cleanup">) {
  return DX_TERMINAL_STATES.includes(session.state) && !["not_started", "in-progress"].includes(session.cleanup);
}
