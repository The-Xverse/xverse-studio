import type {
  Data,
  EnrollmentArtifactKind,
  EnrollmentArtifactResponse,
  HardwareArtifactDownload,
  HardwareArtifactMediaType,
  HardwareComparisonRequest,
  HardwareComparisonView,
  HardwareImportListPage,
  HardwareImportView,
  HardwareResult,
} from "./types";
let csrfToken = "";
export class ApiError extends Error {
  code: string;
  status: number;
  details: Data;
  constructor(status: number, body: Data) {
    super(body.message || body.detail || `Request failed (${status})`);
    this.code = body.code || "REQUEST_FAILED";
    this.status = status;
    this.details = body;
  }
}
export function setCsrfToken(value: string) {
  csrfToken = value;
}
export async function api<T = Data>(
  path: string,
  options: {
    method?: string;
    body?: unknown;
    revision?: string | number;
    key?: string;
    signal?: AbortSignal;
  } = {},
): Promise<T> {
  const method = options.method || "GET";
  const headers: Record<string, string> = { Accept: "application/json" };
  if (options.body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") {
    headers["X-CSRF-Token"] = csrfToken;
  }
  if (options.revision !== undefined)
    headers["If-Match"] = `"${options.revision}"`;
  if (options.key) headers["Idempotency-Key"] = options.key;
  const response = await fetch(`/api/v1${path}`, {
    method,
    headers,
    credentials: "same-origin",
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
    signal: options.signal,
  });
  if (!response.ok) {
    let body: Data = {};
    try {
      body = await response.json();
    } catch {
      /* Body is optional on transport errors. */
    }
    throw new ApiError(response.status, body);
  }
  if (response.status === 204) return {} as T;
  return response.json();
}
export function mutationKey() {
  return crypto.randomUUID();
}
export function items<T>(response: any): T[] {
  return Array.isArray(response)
    ? response
    : response?.items ||
        response?.entries ||
        response?.providers ||
        response?.assets ||
        [];
}
/**
 * Read-only original bytes of a host-enrolled RTL build member. The response is inert
 * evidence of host admission: callers verify decoded size/hash against the selected
 * descriptor tuple before showing verified status. No executable member is readable.
 */
export function readEnrollmentArtifact(
  enrollmentId: string,
  artifactKind: EnrollmentArtifactKind,
  enrollmentSetDigest: string,
  signal?: AbortSignal,
): Promise<EnrollmentArtifactResponse> {
  return api<EnrollmentArtifactResponse>(
    `/providers/renode.verilator/enrollments/${encodeURIComponent(enrollmentId)}` +
      `/artifacts/${artifactKind}?enrollmentSetDigest=${encodeURIComponent(enrollmentSetDigest)}`,
    { signal },
  );
}
/**
 * Read-only typed hardware projection of one run (<=64 KiB). 404: the run's provider has no
 * admitted hardware result; 409: a retained source names another identity; 422: unsupported
 * retained schema. A supported run without retained capture returns null capture/provenance/clocks.
 */
export function readHardwareResult(runId: string, signal?: AbortSignal): Promise<HardwareResult> {
  return api<HardwareResult>(`/runs/${encodeURIComponent(runId)}/hardware-result`, { signal });
}
const ARTIFACT_MEDIA_TYPES: HardwareArtifactMediaType[] = ["application/json", "text/vnd.xverse.vcd"];
/**
 * Contract artifact identity (runtime-and-evidence.md "Hardware Argus source"): `a-` plus the first 32 hex
 * of SHA-256 over the canonical JSON array [runId, fixed member name, original sha256]. Recomputing it
 * from the downloaded bytes binds them to the original digest named by the verified result's opaque ID.
 */
export async function artifactIdOf(runId: string, memberName: string, sha256: string) {
  const canonical = new TextEncoder().encode(JSON.stringify([runId, memberName, sha256]));
  return "a-" + hex(await crypto.subtle.digest("SHA-256", canonical)).slice(0, 32);
}
function hex(buffer: ArrayBuffer) {
  return Array.from(new Uint8Array(buffer), (byte) => byte.toString(16).padStart(2, "0")).join("");
}
/**
 * STV-T007: fetch one verified original hardware artifact as an explicit user download (<= 8 MiB).
 * The browser recomputes SHA-256 and size and refuses anything that differs from the server's
 * Content-Digest, the requested opaque ID or the caller's expected identity. Nothing is previewed,
 * parsed as markup or opened in another tool.
 */
export async function downloadHardwareArtifact(
  runId: string,
  artifactId: string,
  expected: { sha256?: string | null; sizeBytes?: number | null; memberName?: string | null } = {},
  signal?: AbortSignal,
): Promise<HardwareArtifactDownload> {
  const response = await fetch(
    `/api/v1/runs/${encodeURIComponent(runId)}/hardware-artifacts/${encodeURIComponent(artifactId)}`,
    { method: "GET", headers: { Accept: ARTIFACT_MEDIA_TYPES.join(", ") }, credentials: "same-origin", signal },
  );
  if (!response.ok) {
    let body: Data = {};
    try {
      body = await response.json();
    } catch {
      /* Body is optional on transport errors. */
    }
    throw new ApiError(response.status, body);
  }
  const mediaType = (response.headers.get("Content-Type") || "") as HardwareArtifactMediaType;
  const digestHeader = /^sha-256=:([A-Za-z0-9+/]{43}=):$/.exec(response.headers.get("Content-Digest") || "");
  const disposition = /^attachment; filename="([A-Za-z0-9._-]{1,200})"$/.exec(response.headers.get("Content-Disposition") || "");
  const buffer = await response.arrayBuffer();
  const sha256 = "sha256:" + hex(await crypto.subtle.digest("SHA-256", buffer));
  const announced = digestHeader ? "sha256:" + hex(Uint8Array.from(atob(digestHeader[1]), (c) => c.charCodeAt(0)).buffer) : null;
  if (
    !ARTIFACT_MEDIA_TYPES.includes(mediaType) ||
    !disposition ||
    response.headers.get("X-XVerse-Artifact-Id") !== artifactId ||
    announced !== sha256 ||
    buffer.byteLength > 8 * 1024 * 1024 ||
    (expected.sha256 != null && expected.sha256 !== sha256) ||
    (expected.memberName != null && (await artifactIdOf(runId, expected.memberName, sha256)) !== artifactId) ||
    (expected.sizeBytes != null && expected.sizeBytes !== buffer.byteLength)
  )
    throw new ApiError(409, {
      code: "RTL_ARTIFACT_MISMATCH",
      message: "The downloaded artifact does not match its announced or expected identity; it was discarded.",
    });
  return { artifactId, fileName: disposition[1], mediaType, sha256, sizeBytes: buffer.byteLength, blob: new Blob([buffer], { type: mediaType }) };
}
/**
 * STV-T008: inert external evidence import. The original bytes and the user-normalized report are
 * retained as data only; nothing imported is executed. 201 new, 200 identical retry (fresh current).
 */
/**
 * Sends the user's normalized report text verbatim (never re-serialized by the browser), so the
 * server's strict admission still sees duplicate keys or non-integer numbers and refuses them.
 */
export async function importHardwareEvidenceText(
  reportText: string,
  rawBase64: string,
  key: string,
  signal?: AbortSignal,
): Promise<{ status: number; view: HardwareImportView }> {
  const response = await fetch("/api/v1/hardware-evidence/imports", {
    method: "POST",
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
      "X-CSRF-Token": csrfToken,
      "Idempotency-Key": key,
    },
    credentials: "same-origin",
    body: `{"report":${reportText},"rawBase64":${JSON.stringify(rawBase64)}}`,
    signal,
  });
  let body: Data = {};
  try {
    body = await response.json();
  } catch {
    /* Body is optional on transport errors. */
  }
  if (!response.ok) throw new ApiError(response.status, body);
  return { status: response.status, view: body as HardwareImportView };
}
export function listHardwareImports(cursor: string | null, signal?: AbortSignal) {
  const query = cursor === null ? "" : `&cursor=${encodeURIComponent(cursor)}`;
  return api<HardwareImportListPage>(`/hardware-evidence/imports?limit=20${query}`, { signal });
}
export function readHardwareImport(bundleId: string, signal?: AbortSignal) {
  return api<HardwareImportView>(`/hardware-evidence/imports/${encodeURIComponent(bundleId)}`, { signal });
}
/** Typed functional comparison of one run and one import; original decision plus fresh current integrity. */
export function createHardwareComparison(body: HardwareComparisonRequest, key: string, signal?: AbortSignal) {
  return api<HardwareComparisonView>("/hardware-comparisons", { method: "POST", body, key, signal });
}
export function readHardwareComparison(comparisonId: string, signal?: AbortSignal) {
  return api<HardwareComparisonView>(`/hardware-comparisons/${encodeURIComponent(comparisonId)}`, { signal });
}
export { subscribe, mergeRun } from "../features/runs/session";
