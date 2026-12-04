/** The versioned Studio facade. XDL and runtime decisions remain on the server. */
export type Data = Record<string, any>;
export interface Diagnostic {
  code: string;
  message: string;
  severity?: string;
  elementRef?: string;
  remediation?: string;
  source?: Data;
  [key: string]: any;
}
export interface Document {
  content: string;
  format: string;
  path: string;
}
export interface Project {
  projectId: string;
  name: string;
  revision: number;
  documents: Record<string, Document | string>;
  layout?: Data;
  presentationRevision?: number;
  sourceIntegrity?: "intact" | "modified";
  sourceDiagnostics?: Diagnostic[];
  manifest?: Data;
  [key: string]: any;
}
export interface CatalogEntry {
  id?: string;
  entryId?: string;
  name: string;
  description?: string;
  scope?: string;
  maturity?: string;
  limitations?: string[];
  expectedObservations?: string[];
  parameters?: Parameter[];
  [key: string]: any;
}
export interface Parameter {
  documentId?: string;
  scenarioRef?: string;
  id: string;
  label?: string;
  valueType?: string;
  type?: string;
  unit?: string;
  default?: unknown;
  value?: unknown;
  minimum?: number;
  maximum?: number;
  description?: string;
  source?: string;
  enum?: string[];
}
export interface Run {
  runId: string;
  snapshotId: string;
  projectId?: string;
  status?: string;
  state?: string;
  stateVersion: number;
  cleanup?: any;
  evidenceStatus?: string;
  capabilities?: any;
  [key: string]: any;
}
export interface RunEvent {
  digest?: string;
  previousDigest?: string;
  schemaVersion?: string;
  eventId: string;
  runId: string;
  snapshotId: string;
  sequence: string;
  type: string;
  recordedAt?: string | number | null;
  sourceTime?: Data | null;
  source?: Data;
  elementRefs?: string[];
  evidenceClass: string;
  payload: Data;
  evidenceRefs?: any[];
}
export interface Preflight {
  preflightId: string;
  snapshotId: string;
  status: string;
  diagnostics: Diagnostic[];
  expiresAt?: string;
  planDigest?: string;
  [key: string]: any;
}
export interface Page<T> {
  items: T[];
  nextCursor?: string | null;
}
/** Original host-enrolled RTL build receipt / source provenance read (platform 024 enrollment-authoring.md §3). */
export type {
  EnrollmentArtifact,
  EnrollmentArtifactResponse,
} from "../../../../packages/contracts/api";
export type EnrollmentArtifactKind = "build-receipt" | "source-provenance";
/** Read-only typed run hardware result (platform 024 runtime-and-evidence.md "Result model and reducer"). */
export type {
  HardwareCapture,
  HardwareClocks,
  HardwareExecution,
  HardwareProvenance,
  HardwareResult,
  HardwareSource,
  HardwareTrace,
} from "../../../../packages/contracts/api";
/**
 * STV-T007: one verified original retained hardware artifact (GET /runs/{runId}/hardware-artifacts/{artifactId}).
 * The opaque ID is resolved only through the run's immutable hardware manifest; media types are fixed per role.
 */
export type HardwareArtifactMediaType = "application/json" | "text/vnd.xverse.vcd";
export interface HardwareArtifactDownload {
  artifactId: string;
  fileName: string;
  mediaType: HardwareArtifactMediaType;
  sha256: string;
  sizeBytes: number;
  blob: Blob;
}
/** STV-T008 inert external import and typed functional comparison (platform 024 import/comparison contracts). */
export type {
  ExternalHardwareReport,
  HardwareComparisonRequest,
  HardwareComparisonView,
  HardwareImportListPage,
  HardwareImportRequest,
  HardwareImportView,
} from "../../../../packages/contracts/api";
