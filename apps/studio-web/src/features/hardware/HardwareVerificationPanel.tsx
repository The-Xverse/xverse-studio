import { useEffect, useMemo, useRef, useState } from "react";
import { parseDocument } from "yaml";
import { api, ApiError } from "../../api/client";
import type { CatalogEntry, Data, Project } from "../../api/types";
import type { DoAction } from "../../app/App";
import { Badge, Icon, KeyValues } from "../../app/ui";
import { documentContent } from "../model/projection";
import "./hardware.css";

/*
 * Authoring side of the admitted RTL-verification contract (platform 024 enrollment-authoring.md).
 * The panel is attached by the declared Profile namespace, reads the closed enrollment projection
 * from the existing capability response and edits only the documented source leaves through the
 * existing revision-checked document PUTs. It never enrolls, uploads, builds or starts anything; the
 * backend independently admits every tuple at preflight/start.
 */
export const RTL_PROFILE_NAMESPACE = "io.xverse.verification.rtl";
export const RTL_CONTRACT_REF = "urn:xverse:verification:m55-apb3-reference:v1";
export const RTL_PROVIDER_ID = "renode.verilator";
const API_VERSION = "xverse.io/xdl/v1alpha1";
const RESOURCE_NAMESPACE = "org.xverse.studio.rtl";
const CASES = ["poll-and-irq", "irq-disconnected"] as const;
type CaseId = (typeof CASES)[number];
const TRACES: Record<"none" | "vcd", Data> = {
  none: { format: "none" },
  vcd: {
    format: "vcd",
    maxBytes: 8388608,
    maxCycles: 110000,
    signalSet: "reference-public-v1",
  },
};
const CASE_LABELS: Record<CaseId, string> = {
  "poll-and-irq": "Poll and IRQ (expected firmware pass)",
  "irq-disconnected": "IRQ disconnected (expected IRQ failure)",
};
export const ENROLL_DIAGNOSTIC = "Enroll the reference bundle on this host";
export const ENROLL_COMMAND =
  "xverse-studio --renode-root <RENODE_ROOT> --rtl-reference-bundle <REFERENCE_BUNDLE_DIRECTORY> --rtl-trust-record <TRUST_RECORD_FILE>";
const DIGEST = /^sha256:[0-9a-f]{64}$/;
const ARTIFACT_URI = /^urn:xverse:artifact:sha256:[0-9a-f]{64}$/;
const ENROLLMENT_ID = /^rtl-enrollment-[0-9a-f]{64}$/;
const REVISION = /^[0-9a-f]{40}$/;
const MAX_DESCRIPTION = 1024;
const MAX_EXTENSION_BYTES = 16 * 1024;
type Key =
  | "component"
  | "system"
  | "deployment"
  | "scenario"
  | "experimentProfile"
  | "rtlProfile";
const IDENTITIES: Record<Key, [string, string]> = {
  component: ["Component", "reference-firmware"],
  system: ["System", "m55-reference"],
  deployment: ["Deployment", "local-reference"],
  scenario: ["Scenario", "reference-case"],
  experimentProfile: ["Profile", "experiment-lite"],
  rtlProfile: ["Profile", "rtl-verification"],
};
type Path = (string | number)[];
type Token =
  | "FIRMWARE_URI"
  | "FIRMWARE_DIGEST"
  | "MODEL_URI"
  | "MODEL_DIGEST"
  | "BUILD_RECEIPT_URI"
  | "BUILD_RECEIPT_DIGEST"
  | "CASE_ID"
  | "IRQ_CONNECTED"
  | "TRACE";
const RTL: Path = ["extensions", RTL_PROFILE_NAMESPACE];
// The only variable leaves, in the fixed order of enrollment-authoring.md §5.
const LEAVES: Partial<Record<Key, [Path, Token][]>> = {
  deployment: [
    [["spec", "artifacts", 0, "sourceRef"], "FIRMWARE_URI"],
    [["spec", "artifacts", 0, "digest"], "FIRMWARE_DIGEST"],
    [["spec", "artifacts", 1, "sourceRef"], "MODEL_URI"],
    [["spec", "artifacts", 1, "digest"], "MODEL_DIGEST"],
    [["spec", "artifacts", 2, "sourceRef"], "BUILD_RECEIPT_URI"],
    [["spec", "artifacts", 2, "digest"], "BUILD_RECEIPT_DIGEST"],
  ],
  scenario: [
    [[...RTL, "firmwareArtifact", "uri"], "FIRMWARE_URI"],
    [[...RTL, "firmwareArtifact", "sha256"], "FIRMWARE_DIGEST"],
    [[...RTL, "modelArtifact", "uri"], "MODEL_URI"],
    [[...RTL, "modelArtifact", "sha256"], "MODEL_DIGEST"],
    [[...RTL, "buildReceiptDigest"], "BUILD_RECEIPT_DIGEST"],
    [["spec", "initialConditions", "caseId"], "CASE_ID"],
    [[...RTL, "caseId"], "CASE_ID"],
    [[...RTL, "irq", "connected"], "IRQ_CONNECTED"],
    [[...RTL, "trace"], "TRACE"],
  ],
};
const ARTIFACT_IDS = ["firmware", "model", "receipt"];

export interface ArtifactMember {
  uri: string;
  sha256: string;
  sizeBytes: number;
}
export interface EnrolledBuild {
  enrollmentId: string;
  contractRef: string;
  sourceRevision: string;
  dirtyDiffDigest: null;
  bundleManifestDigest: string;
  rtlSourceDigest: string;
  traceCapability: "none" | "vcd";
  verificationReceiptDigest: string;
  approvedToolIdentityDigest: string;
  firmwareArtifact: ArtifactMember;
  modelArtifact: ArtifactMember;
  buildReceipt: ArtifactMember;
  sourceProvenance: ArtifactMember;
}
export type Inventory =
  | { status: "absent" | "unavailable"; reason: string }
  | {
      status: "ready";
      installationDigest: string | null;
      enrollmentSetDigest: string;
      traceFormats: string[];
      builds: EnrolledBuild[];
    };
/** Opaque per-project state the App keeps so an incomplete save survives view changes. */
export interface HardwareHold {
  projectId: string;
  state: "applying" | "incomplete";
  reason: string;
  candidate?: Record<string, string>;
}

// ---------------------------------------------------------------- parsing helpers
function isObject(value: unknown): value is Data {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
function strictEqual(left: unknown, right: unknown): boolean {
  if (Array.isArray(left) || Array.isArray(right))
    return (
      Array.isArray(left) &&
      Array.isArray(right) &&
      left.length === right.length &&
      left.every((item, index) => strictEqual(item, right[index]))
    );
  if (isObject(left) || isObject(right)) {
    if (!isObject(left) || !isObject(right)) return false;
    const keys = Object.keys(left);
    return (
      keys.length === Object.keys(right).length &&
      keys.every((key) => Object.hasOwn(right, key) && strictEqual(left[key], right[key]))
    );
  }
  return left === right;
}
function canonical(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(canonical).join(",")}]`;
  if (isObject(value))
    return `{${Object.keys(value)
      .sort()
      .map((key) => `${JSON.stringify(key)}:${canonical(value[key])}`)
      .join(",")}}`;
  return JSON.stringify(value);
}
function read(value: unknown, path: Path): unknown {
  let current: unknown = value;
  for (const part of path) {
    if (typeof part === "number") {
      if (!Array.isArray(current) || part >= current.length) return undefined;
      current = current[part];
    } else {
      if (!isObject(current) || !Object.hasOwn(current, part)) return undefined;
      current = current[part];
    }
  }
  return current;
}
function write(value: Data, path: Path, item: unknown) {
  const parent = read(value, path.slice(0, -1));
  const last = path[path.length - 1];
  if (typeof last === "number" ? !Array.isArray(parent) || last >= parent.length : !isObject(parent))
    throw new Error("A documented source leaf is missing.");
  (parent as any)[last] = item;
}
export function pointer(path: Path) {
  return "/" + path.map((part) => String(part).replaceAll("~", "~0").replaceAll("/", "~1")).join("/");
}
export function isToken(value: unknown): value is string {
  return typeof value === "string" && value.startsWith("{{") && value.endsWith("}}");
}
export function unresolvedTokens(value: unknown, path: Path = []): { pointer: string; token: string }[] {
  if (isToken(value)) return [{ pointer: pointer(path), token: value.slice(2, -2) }];
  if (Array.isArray(value)) return value.flatMap((item, index) => unresolvedTokens(item, [...path, index]));
  if (isObject(value)) return Object.entries(value).flatMap(([key, item]) => unresolvedTokens(item, [...path, key]));
  return [];
}
/** Parse authored source without executing anything; duplicate keys are reported, never resolved. */
export function parseSource(content: string, format: string): { value?: unknown; error?: string } {
  try {
    const parsed = parseDocument(content, { uniqueKeys: true, prettyErrors: false });
    if (parsed.errors.length) return { error: "The source has parser errors or duplicate keys." };
    return { value: format === "json" ? JSON.parse(content) : parsed.toJS({ maxAliasCount: 0 }) };
  } catch {
    return { error: "The source cannot be parsed." };
  }
}
function identityKey(value: unknown): Key | undefined {
  if (!isObject(value) || value.apiVersion !== API_VERSION || !isObject(value.metadata)) return undefined;
  if (value.metadata.namespace !== RESOURCE_NAMESPACE) return undefined;
  return (Object.keys(IDENTITIES) as Key[]).find(
    (key) => IDENTITIES[key][0] === value.kind && IDENTITIES[key][1] === value.metadata.name,
  );
}
/** The panel attaches by admitted Profile contract, never by blueprint name or industry. */
export function declaresHardwareProfile(project: Project | null) {
  if (!project) return false;
  return Object.values(project.documents).some((document) => {
    const content = documentContent(document);
    if (!content.includes(RTL_PROFILE_NAMESPACE)) return false;
    const { value } = parseSource(content, typeof document === "string" ? "yaml" : document.format);
    return isObject(value) && value.kind === "Profile" && isObject(value.spec) && value.spec.extensionNamespace === RTL_PROFILE_NAMESPACE;
  });
}
/**
 * Developer lane (platform 025 design.md §7.11): the lane is fixed at project creation by the DX route,
 * which writes the Scenario experiment parameter `dx-lane == "developer"`. Read-only; never inferred
 * from the project name, blueprint or provider.
 */
export function declaresDeveloperProfile(project: Project | null) {
  if (!project) return false;
  return Object.values(project.documents).some((document) => {
    const content = documentContent(document);
    if (!content.includes("dx-lane")) return false;
    const { value } = parseSource(content, typeof document === "string" ? "yaml" : document.format);
    if (!isObject(value) || value.kind !== "Scenario" || !isObject(value.extensions)) return false;
    const intent = value.extensions["io.xverse.experiment"];
    return (
      isObject(intent) &&
      Array.isArray(intent.parameters) &&
      intent.parameters.some((parameter) => isObject(parameter) && parameter.id === "dx-lane" && parameter.value === "developer")
    );
  });
}
/** Routing of the hardware panels: developer projects go to the developer session panel; formal ones are unchanged. */
export function hardwareLane(project: Project | null): "developer" | "formal" | null {
  if (declaresDeveloperProfile(project)) return "developer";
  return declaresHardwareProfile(project) ? "formal" : null;
}
/** Read-only lane badge of a developer project (formal panels carry no badge and render as before). */
export function LaneBadge() {
  return (
    <span className="hardware-lane-badge" role="note">
      <Badge tone="warning">Developer lane</Badge>
      <span className="hardware-lane-scope">exploratory · no verdict</span>
    </span>
  );
}

// ---------------------------------------------------------------- inventory projection
function member(value: unknown, maximum: number): value is ArtifactMember {
  return (
    isObject(value) &&
    strictEqual(Object.keys(value).sort(), ["sha256", "sizeBytes", "uri"]) &&
    typeof value.uri === "string" &&
    ARTIFACT_URI.test(value.uri) &&
    typeof value.sha256 === "string" &&
    DIGEST.test(value.sha256) &&
    value.uri.slice(value.uri.lastIndexOf(":") + 1) === value.sha256.slice(7) &&
    Number.isInteger(value.sizeBytes) &&
    value.sizeBytes >= 1 &&
    value.sizeBytes <= maximum
  );
}
const BUILD_KEYS = [
  "approvedToolIdentityDigest",
  "buildReceipt",
  "bundleManifestDigest",
  "contractRef",
  "dirtyDiffDigest",
  "enrollmentId",
  "firmwareArtifact",
  "modelArtifact",
  "rtlSourceDigest",
  "sourceProvenance",
  "sourceRevision",
  "traceCapability",
  "verificationReceiptDigest",
];
function enrolledBuild(value: unknown): value is EnrolledBuild {
  return (
    isObject(value) &&
    strictEqual(Object.keys(value).sort(), BUILD_KEYS) &&
    typeof value.enrollmentId === "string" &&
    ENROLLMENT_ID.test(value.enrollmentId) &&
    value.contractRef === RTL_CONTRACT_REF &&
    typeof value.sourceRevision === "string" &&
    REVISION.test(value.sourceRevision) &&
    value.dirtyDiffDigest === null &&
    ["bundleManifestDigest", "rtlSourceDigest", "verificationReceiptDigest", "approvedToolIdentityDigest"].every(
      (field) => typeof value[field] === "string" && DIGEST.test(value[field]),
    ) &&
    ["none", "vcd"].includes(value.traceCapability) &&
    member(value.firmwareArtifact, 1048576) &&
    member(value.modelArtifact, 16777216) &&
    member(value.buildReceipt, 1048576) &&
    member(value.sourceProvenance, 65536)
  );
}
const EXTENSION_KEYS = [
  "caseIds",
  "contractRefs",
  "contractVersion",
  "enrolledBuilds",
  "enrollmentSetDigest",
  "externalComparison",
  "installationDigest",
  "profileNamespace",
  "resultSchema",
  "traceFormats",
];
/** Closed projection checks from enrollment.schema.json; anything else is unavailable, never guessed. */
export function readInventory(capabilities: Data | undefined): Inventory {
  const providers = Array.isArray(capabilities?.providers) ? capabilities.providers : [];
  const descriptor = providers.find((provider: Data) => provider?.providerId === RTL_PROVIDER_ID);
  if (!descriptor)
    return { status: "absent", reason: "The renode.verilator provider is not installed on this Studio host." };
  const extension = descriptor.hardwareVerification;
  if (!isObject(extension))
    return { status: "unavailable", reason: "The provider descriptor publishes no hardware-verification enrollment projection." };
  const traceFormats = extension.traceFormats;
  const builds = extension.enrolledBuilds;
  const bytes = new TextEncoder().encode(canonical(extension)).byteLength;
  const valid =
    strictEqual(Object.keys(extension).sort(), EXTENSION_KEYS) &&
    extension.contractVersion === "1.0" &&
    extension.profileNamespace === RTL_PROFILE_NAMESPACE &&
    strictEqual(extension.contractRefs, [RTL_CONTRACT_REF]) &&
    extension.resultSchema === "xverse.hardware-result/1.0" &&
    strictEqual(extension.caseIds, [...CASES]) &&
    (strictEqual(traceFormats, ["none"]) || strictEqual(traceFormats, ["none", "vcd"])) &&
    extension.externalComparison === (traceFormats.length === 2) &&
    typeof extension.enrollmentSetDigest === "string" &&
    DIGEST.test(extension.enrollmentSetDigest) &&
    Array.isArray(builds) &&
    builds.length <= 4 &&
    builds.every(enrolledBuild) &&
    (builds.length === 0
      ? extension.installationDigest === null
      : typeof extension.installationDigest === "string" && DIGEST.test(extension.installationDigest)) &&
    builds.every((build: EnrolledBuild, index: number) => index === 0 || builds[index - 1].enrollmentId < build.enrollmentId) &&
    new Set(builds.map((b: EnrolledBuild) => [b.firmwareArtifact.sha256, b.modelArtifact.sha256, b.buildReceipt.sha256].join("|"))).size ===
      builds.length &&
    bytes <= MAX_EXTENSION_BYTES;
  if (!valid)
    return {
      status: "unavailable",
      reason: "The enrollment projection has an unknown version or a malformed or over-limit shape. Typed selection is unavailable; the project source stays accessible.",
    };
  return {
    status: "ready",
    installationDigest: extension.installationDigest,
    enrollmentSetDigest: extension.enrollmentSetDigest,
    traceFormats: [...traceFormats],
    builds: builds as EnrolledBuild[],
  };
}

// ---------------------------------------------------------------- source analysis
interface Located {
  documentId: string;
  path: string;
  format: string;
  content: string;
  value: Data;
}
interface Analysis {
  located: Partial<Record<Key, Located>>;
  refusals: string[];
  tokens: { path: string; pointer: string; token: string }[];
  extension?: Data;
  recorded?: { firmware: string; model: string; receipt: string; consistent: boolean };
  caseId?: string;
  trace?: unknown;
}
function masked(key: Key, value: Data): Data {
  const copy = structuredClone(value);
  if (isObject(copy.metadata) && Object.hasOwn(copy.metadata, "description")) {
    const description = copy.metadata.description;
    if (typeof description === "string" && description.length > 0 && description.length <= MAX_DESCRIPTION)
      delete copy.metadata.description;
  }
  for (const [path] of LEAVES[key] || []) {
    try {
      write(copy, path, "<variable>");
    } catch {
      /* A missing leaf stays a difference from the template. */
    }
  }
  return copy;
}
function analyze(project: Project, template: Partial<Record<Key, Data>> | null): Analysis {
  const located: Partial<Record<Key, Located>> = {};
  const refusals: string[] = [];
  const tokens: Analysis["tokens"] = [];
  let resources = 0;
  for (const [documentId, document] of Object.entries(project.documents)) {
    const content = documentContent(document);
    const format = typeof document === "string" ? "yaml" : document.format;
    const path = typeof document === "string" ? documentId : document.path;
    const parsed = parseSource(content, format);
    if (parsed.error) {
      refusals.push(`${path}: ${parsed.error}`);
      continue;
    }
    if (isObject(parsed.value) && typeof parsed.value.kind === "string") resources++;
    for (const found of unresolvedTokens(parsed.value)) tokens.push({ path, ...found });
    const key = identityKey(parsed.value);
    if (!key) continue;
    if (located[key]) refusals.push(`${IDENTITIES[key].join(" ")} is declared more than once.`);
    located[key] = { documentId, path, format, content, value: parsed.value as Data };
  }
  for (const key of Object.keys(IDENTITIES) as Key[])
    if (!located[key]) refusals.push(`Missing ${IDENTITIES[key].join(" ")}.`);
  if (resources !== 6) refusals.push("The project must contain exactly the six reference resources.");
  for (const key of ["deployment", "scenario"] as Key[])
    if (located[key] && located[key]!.format !== "json")
      refusals.push(`${located[key]!.path} is ${located[key]!.format.toUpperCase()}; typed editing writes JSON only. Edit it in source mode.`);
  if (!template) refusals.push("The pinned reference contract template is not loaded yet or is unavailable.");
  else
    for (const key of Object.keys(IDENTITIES) as Key[]) {
      const actual = located[key];
      if (actual && template[key] && !strictEqual(masked(key, actual.value), masked(key, template[key]!)))
        refusals.push(`${actual.path} differs from the fixed reference contract (unknown or unsupported content is preserved, not edited).`);
    }
  const scenario = located.scenario?.value;
  const extension = read(scenario, RTL);
  const firmware = read(scenario, [...RTL, "firmwareArtifact", "sha256"]);
  const model = read(scenario, [...RTL, "modelArtifact", "sha256"]);
  const receipt = read(scenario, [...RTL, "buildReceiptDigest"]);
  const deployment = located.deployment?.value;
  const recorded =
    typeof firmware === "string" && typeof model === "string" && typeof receipt === "string"
      ? {
          firmware,
          model,
          receipt,
          consistent:
            read(deployment, ["spec", "artifacts", 0, "digest"]) === firmware &&
            read(deployment, ["spec", "artifacts", 1, "digest"]) === model &&
            read(deployment, ["spec", "artifacts", 2, "digest"]) === receipt,
        }
      : undefined;
  const caseId = read(scenario, [...RTL, "caseId"]);
  return {
    located,
    refusals,
    tokens,
    extension: isObject(extension) ? extension : undefined,
    recorded,
    caseId: typeof caseId === "string" ? caseId : undefined,
    trace: read(scenario, [...RTL, "trace"]),
  };
}
function templateFrom(entry: Data | null): Partial<Record<Key, Data>> | null {
  if (!entry || !isObject(entry.documents)) return null;
  const result: Partial<Record<Key, Data>> = {};
  for (const [name, content] of Object.entries(entry.documents)) {
    if (typeof content !== "string") return null;
    const { value } = parseSource(content, name.endsWith(".json") ? "json" : "yaml");
    const key = identityKey(value);
    if (!key || result[key]) return null;
    result[key] = value as Data;
  }
  return Object.keys(result).length === 6 ? result : null;
}

// ---------------------------------------------------------------- candidate computation
export interface Selection {
  enrollmentSetDigest: string;
  enrollmentId: string;
  caseId: CaseId;
  traceFormat: "none" | "vcd";
}
interface Candidate {
  key: Key;
  documentId: string;
  path: string;
  content: string;
  changed: boolean;
  leaves: { pointer: string; from: unknown; to: unknown }[];
}
function candidates(analysis: Analysis, build: EnrolledBuild, selection: Selection): Candidate[] {
  const values: Record<Token, unknown> = {
    FIRMWARE_URI: build.firmwareArtifact.uri,
    FIRMWARE_DIGEST: build.firmwareArtifact.sha256,
    MODEL_URI: build.modelArtifact.uri,
    MODEL_DIGEST: build.modelArtifact.sha256,
    BUILD_RECEIPT_URI: build.buildReceipt.uri,
    BUILD_RECEIPT_DIGEST: build.buildReceipt.sha256,
    CASE_ID: selection.caseId,
    IRQ_CONNECTED: selection.caseId === "poll-and-irq",
    TRACE: TRACES[selection.traceFormat],
  };
  return (["deployment", "scenario"] as Key[]).map((key) => {
    const located = analysis.located[key]!;
    const value = structuredClone(located.value);
    if (key === "deployment" && !ARTIFACT_IDS.every((id, index) => read(value, ["spec", "artifacts", index, "id"]) === id))
      throw new Error("Deployment artifacts are not in the fixed firmware/model/receipt order.");
    const leaves = [];
    for (const [path, token] of LEAVES[key]!) {
      const from = read(value, path);
      write(value, path, structuredClone(values[token]));
      if (!strictEqual(from, values[token])) leaves.push({ pointer: pointer(path), from, to: values[token] });
    }
    // Deterministic serialization of the touched JSON object; the other documents keep their bytes.
    const content = JSON.stringify(value, null, 2) + "\n";
    return { key, documentId: located.documentId, path: located.path, content, changed: content !== located.content, leaves };
  });
}
/** Pure Apply preview: refusal reasons, or the two complete candidate documents for one tuple. */
export function previewApply(project: Project, templateEntry: Data | null, build: EnrolledBuild, selection: Selection) {
  const analysis = analyze(project, templateFrom(templateEntry));
  if (analysis.refusals.length) return { refusals: analysis.refusals, candidates: [] as Candidate[] };
  return { refusals: [] as string[], candidates: candidates(analysis, build, selection) };
}
function draftDeferral(project: Project): string | undefined {
  try {
    for (const [documentId, document] of Object.entries(project.documents)) {
      const draft = sessionStorage.getItem(`studio.draft.${project.projectId}.${documentId}`);
      if (draft !== null && draft !== documentContent(document))
        return `An unsaved source draft exists for ${typeof document === "string" ? documentId : document.path}. Save or discard it in the source editor before Apply.`;
    }
  } catch {
    return "Browser draft storage is unavailable, so an unread source draft cannot be ruled out. Apply is deferred.";
  }
  return undefined;
}
function display(value: unknown) {
  if (value === undefined) return "absent";
  if (isToken(value)) return `unresolved ${value}`;
  return typeof value === "string" ? value : JSON.stringify(value);
}

// ---------------------------------------------------------------- original member inspection
type MemberKind = "build-receipt" | "source-provenance";
interface MemberView {
  key: string;
  status: "loading" | "verified" | "error";
  text?: string;
  bytes?: Uint8Array;
  fileName?: string;
  message?: string;
}
async function sha256(bytes: Uint8Array) {
  const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", bytes as BufferSource));
  return "sha256:" + Array.from(hash, (byte) => byte.toString(16).padStart(2, "0")).join("");
}
function decodeBase64(text: string) {
  if (!/^(?:[A-Za-z0-9+/]{4})*(?:[A-Za-z0-9+/]{2}==|[A-Za-z0-9+/]{3}=)?$/.test(text) || text.length < 4)
    throw new Error("The response is not canonical Base64.");
  const binary = atob(text);
  return Uint8Array.from(binary, (character) => character.charCodeAt(0));
}
async function verifiedMember(build: EnrolledBuild, setDigest: string, kind: MemberKind, signal: AbortSignal) {
  const expected = kind === "build-receipt" ? build.buildReceipt : build.sourceProvenance;
  const fileName = kind === "build-receipt" ? "build-receipt.json" : "reference-provenance.json";
  const response = await api<Data>(
    `/providers/${RTL_PROVIDER_ID}/enrollments/${build.enrollmentId}/artifacts/${kind}?enrollmentSetDigest=${encodeURIComponent(setDigest)}`,
    { signal },
  );
  const artifact = response.artifact;
  if (
    !strictEqual(Object.keys(response).sort(), ["artifact", "artifactKind", "contentBase64", "encoding", "enrollmentId", "enrollmentSetDigest", "providerId", "schemaVersion"]) ||
    response.schemaVersion !== "xverse.rtl-enrollment-artifact/1.0" ||
    response.providerId !== RTL_PROVIDER_ID ||
    response.enrollmentId !== build.enrollmentId ||
    response.enrollmentSetDigest !== setDigest ||
    response.artifactKind !== kind ||
    response.encoding !== "base64" ||
    typeof response.contentBase64 !== "string" ||
    !isObject(artifact) ||
    !strictEqual(Object.keys(artifact).sort(), ["fileName", "mediaType", "sha256", "sizeBytes", "uri"]) ||
    artifact.fileName !== fileName ||
    artifact.mediaType !== "application/json" ||
    artifact.uri !== expected.uri ||
    artifact.sha256 !== expected.sha256 ||
    artifact.sizeBytes !== expected.sizeBytes
  )
    throw new Error("The host response does not match the selected enrolled member.");
  const bytes = decodeBase64(response.contentBase64);
  if (bytes.byteLength !== expected.sizeBytes || (await sha256(bytes)) !== expected.sha256)
    throw new Error("The returned bytes do not match the enrolled size and SHA-256. Nothing is shown as verified.");
  const text = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  JSON.parse(text);
  return { text, bytes, fileName };
}

// ---------------------------------------------------------------- reload comparison
interface Reconciliation {
  projectId: string;
  revision: number;
  documents: { documentId: string; path: string; outcome: "committed" | "not-committed" | "changed-elsewhere" | "missing" }[];
}
const RECONCILIATION_LABELS: Record<Reconciliation["documents"][number]["outcome"], string> = {
  committed: "committed: current source equals the applied candidate",
  "not-committed": "not committed: current source is unchanged from before Apply",
  "changed-elsewhere": "not committed: current source was changed by another save",
  missing: "missing from the current revision",
};

// ---------------------------------------------------------------- component
export function HardwareVerificationPanel({
  project,
  catalog,
  capabilities,
  sourceOpen,
  hold,
  doAction,
  refreshCapabilities,
  isCurrent,
  beginApply,
  commitRevision,
  finishApply,
  reloadProject,
}: {
  project: Project;
  catalog: CatalogEntry[];
  capabilities: Data;
  sourceOpen: boolean;
  hold: HardwareHold | null;
  doAction: DoAction;
  refreshCapabilities: () => Promise<Data | undefined>;
  isCurrent: (projectId: string) => boolean;
  beginApply: (projectId: string) => void;
  commitRevision: (saved: Project) => boolean;
  finishApply: (projectId: string, outcome: "applied" | "aborted" | "incomplete", candidate?: Record<string, string>) => void;
  reloadProject: (projectId: string) => Promise<Project | undefined>;
}) {
  const reference = catalog.find(
    (entry) => entry.hardwareVerification?.contractRef === RTL_CONTRACT_REF && entry.hardwareVerification?.profileNamespace === RTL_PROFILE_NAMESPACE,
  );
  const referenceId = reference?.entryId || reference?.id || "";
  const [templateEntry, setTemplateEntry] = useState<Data | null>(null),
    [templateError, setTemplateError] = useState(""),
    [schema, setSchema] = useState<Data | null>(null),
    [selection, setSelection] = useState<Partial<Selection>>({}),
    [status, setStatus] = useState<{ tone: string; text: string } | null>(null),
    [inFlight, setInFlight] = useState(false),
    [memberView, setMemberView] = useState<MemberView | null>(null),
    [reconciliation, setReconciliation] = useState<Reconciliation | null>(null);
  const memberRequest = useRef<{ sequence: number; controller?: AbortController }>({ sequence: 0 });
  useEffect(() => {
    let active = true;
    setTemplateEntry(null);
    setTemplateError("");
    if (!referenceId) {
      setTemplateError("No catalog blueprint declares this reference contract.");
      return;
    }
    api<Data>(`/catalog/${encodeURIComponent(referenceId)}`)
      .then((entry) => active && setTemplateEntry(entry))
      .catch(() => active && setTemplateError("The pinned reference blueprint could not be read."));
    api<Data>(`/profiles/${RTL_PROFILE_NAMESPACE}`)
      .then((entry) => active && setSchema(isObject(entry.schema) ? entry.schema : null))
      .catch(() => active && setSchema(null));
    return () => {
      active = false;
    };
  }, [referenceId]);
  // A different project or revision invalidates any pending member read for the old selection.
  useEffect(() => {
    memberRequest.current.sequence++;
    memberRequest.current.controller?.abort();
    setMemberView(null);
  }, [project.projectId, selection.enrollmentId, selection.enrollmentSetDigest]);
  useEffect(() => {
    setSelection({});
    setStatus(null);
    setReconciliation(null);
  }, [project.projectId]);
  const template = useMemo(() => templateFrom(templateEntry), [templateEntry]);
  const analysis = useMemo(() => analyze(project, template), [project, template]);
  const inventory = useMemo(() => readInventory(capabilities), [capabilities]);
  const builds = inventory.status === "ready" ? inventory.builds : [];
  // Recover the selection from the source's complete tuple; never auto-select the first or latest entry.
  const recovered =
    analysis.recorded?.consistent && inventory.status === "ready"
      ? builds.find(
          (build) =>
            build.firmwareArtifact.sha256 === analysis.recorded!.firmware &&
            build.modelArtifact.sha256 === analysis.recorded!.model &&
            build.buildReceipt.sha256 === analysis.recorded!.receipt,
        )
      : undefined;
  const recordedUnavailable =
    analysis.recorded && [analysis.recorded.firmware, analysis.recorded.model, analysis.recorded.receipt].every((d) => DIGEST.test(d)) && !recovered;
  const effective: Partial<Selection> = {
    enrollmentSetDigest: inventory.status === "ready" ? inventory.enrollmentSetDigest : undefined,
    enrollmentId: selection.enrollmentId ?? recovered?.enrollmentId,
    caseId: selection.caseId ?? (CASES.includes(analysis.caseId as CaseId) ? (analysis.caseId as CaseId) : undefined),
    traceFormat: selection.traceFormat ?? (isObject(analysis.trace) && analysis.trace.format === "vcd" ? "vcd" : "none"),
  };
  const build = builds.find((candidate) => candidate.enrollmentId === effective.enrollmentId);
  // Trace choices are the intersection of host formats and the selected build's capability.
  const traceChoices: string[] = ["none"];
  if (inventory.status === "ready" && inventory.traceFormats.includes("vcd") && build?.traceCapability === "vcd") traceChoices.push("vcd");
  const heldHere = hold?.projectId === project.projectId && hold.state === "incomplete" ? hold : null;
  let preview: Candidate[] | null = null,
    previewError = "";
  if (build && effective.caseId && effective.traceFormat && !analysis.refusals.length) {
    try {
      preview = candidates(analysis, build, effective as Selection);
    } catch (error) {
      previewError = error instanceof Error ? error.message : "The preview cannot be computed.";
    }
  }
  const applyBlocked =
    inFlight
      ? "Apply is in progress."
      : heldHere
        ? "Source update incomplete; reload and compare before applying again."
        : inventory.status !== "ready" || !builds.length
          ? ENROLL_DIAGNOSTIC + "."
          : analysis.refusals.length
            ? "Typed editing is unavailable for this source set."
            : !build
              ? "Select an enrolled build explicitly."
              : !traceChoices.includes(effective.traceFormat || "none")
                ? "The selected trace mode is not admitted for this build."
                : previewError
                  ? previewError
                  : sourceOpen
                    ? "Close the XDL source editor first, saving or discarding drafts there."
                    : preview && !preview.some((item) => item.changed)
                      ? "The selected build, case and trace are already applied."
                      : "";

  async function apply() {
    const projectId = project.projectId,
      base = project,
      chosen = effective as Selection,
      planned = preview;
    if (!planned || applyBlocked || !isCurrent(projectId)) return;
    const deferral = draftDeferral(base);
    if (deferral) {
      setStatus({ tone: "warning", text: deferral });
      return;
    }
    // 1. Current enrollment immediately before any write.
    const refreshed = readInventory(await refreshCapabilities());
    if (!isCurrent(projectId)) return;
    const entry = refreshed.status === "ready" ? refreshed.builds.find((b) => b.enrollmentId === chosen.enrollmentId) : undefined;
    if (
      refreshed.status !== "ready" ||
      refreshed.enrollmentSetDigest !== chosen.enrollmentSetDigest ||
      !entry ||
      !strictEqual(entry, build) ||
      (chosen.traceFormat === "vcd" && !(refreshed.traceFormats.includes("vcd") && entry.traceCapability === "vcd"))
    ) {
      setStatus({ tone: "warning", text: "Enrolled builds changed on this host. Review the refreshed preview before applying; nothing was saved." });
      return;
    }
    const current = await api<Project>(`/projects/${encodeURIComponent(projectId)}`);
    if (!isCurrent(projectId)) return;
    if (current.revision !== base.revision) {
      setStatus({ tone: "warning", text: "The project has a newer revision. Reload and review the preview; nothing was saved." });
      return;
    }
    const changed = planned.filter((item) => item.changed);
    const candidate = Object.fromEntries(planned.map((item) => [item.documentId, item.content]));
    beginApply(projectId);
    setInFlight(true);
    setStatus({ tone: "info", text: "Saving Deployment, then Scenario, with chained revisions…" });
    let revision = base.revision;
    const superseded = new Error("The project load or selection changed while saving.");
    try {
      // 2–3. Deployment then Scenario; each PUT uses the revision the previous save returned.
      for (const item of changed) {
        const saved = await api<Project>(`/projects/${encodeURIComponent(projectId)}/documents/${encodeURIComponent(item.documentId)}`, {
          method: "PUT",
          revision,
          body: { format: "json", content: item.content },
        });
        if (!isCurrent(projectId)) throw superseded;
        if (saved.projectId !== projectId || saved.revision <= revision || !commitRevision(saved))
          throw new Error("The save response is not the next revision of this project.");
        revision = saved.revision;
      }
      // 4. Read back the exact committed sources and the current enrollment set.
      const [after, readback] = await Promise.all([api<Project>(`/projects/${encodeURIComponent(projectId)}`), refreshCapabilities()]);
      if (!isCurrent(projectId)) throw superseded;
      const latest = readInventory(readback);
      const exact =
        after.revision === revision &&
        Object.keys(after.documents).length === Object.keys(base.documents).length &&
        Object.entries(base.documents).every(([documentId, document]) =>
          documentContent(after.documents[documentId] ?? "") === (candidate[documentId] ?? documentContent(document)),
        ) &&
        latest.status === "ready" &&
        latest.enrollmentSetDigest === chosen.enrollmentSetDigest &&
        latest.builds.some((b) => b.enrollmentId === chosen.enrollmentId);
      if (!exact) throw new Error("Read-back differs from the applied candidate.");
      finishApply(projectId, "applied");
      setReconciliation(null);
      setSelection({});
      setStatus({ tone: "success", text: "Enrolled build applied. Run a new preflight; backend admission independently verifies the tuple." });
    } catch {
      // Keyed by project: an interrupted chain stays reconcilable even after a project switch.
      finishApply(projectId, "incomplete", candidate);
      if (isCurrent(projectId)) setStatus({ tone: "danger", text: "Source update incomplete; reload and compare." });
    } finally {
      setInFlight(false);
    }
  }
  async function reconcile() {
    const projectId = project.projectId,
      candidate = heldHere?.candidate || {},
      before = project;
    // The App's load guards already drop a superseded load (it then returns nothing); this closure's
    // render generation is necessarily older than the reload it just started.
    const loaded = await reloadProject(projectId);
    if (!loaded || loaded.projectId !== projectId) return;
    // Inspect which of the two candidate documents actually committed; nothing is rolled back or retried.
    const documents = Object.entries(candidate).map(([documentId, content]) => {
      const current = loaded.documents[documentId];
      const path = current === undefined ? documentId : typeof current === "string" ? documentId : current.path;
      const now = current === undefined ? undefined : documentContent(current);
      const previous = before.documents[documentId] === undefined ? undefined : documentContent(before.documents[documentId]);
      return {
        documentId,
        path,
        outcome:
          now === undefined
            ? ("missing" as const)
            : now === content
              ? ("committed" as const)
              : now === previous
                ? ("not-committed" as const)
                : ("changed-elsewhere" as const),
      };
    });
    setReconciliation({ projectId, revision: loaded.revision, documents });
    setStatus({
      tone: "info",
      text: `Current revision ${loaded.revision} loaded. Compare it with the preview below, then choose Apply again or another build.`,
    });
  }
  function inspect(kind: MemberKind) {
    if (!build || inventory.status !== "ready") return;
    const key = `${inventory.enrollmentSetDigest}:${build.enrollmentId}:${kind}`;
    memberRequest.current.controller?.abort();
    const controller = new AbortController(),
      sequence = ++memberRequest.current.sequence;
    memberRequest.current.controller = controller;
    setMemberView({ key, status: "loading" });
    verifiedMember(build, inventory.enrollmentSetDigest, kind, controller.signal)
      .then((value) => sequence === memberRequest.current.sequence && setMemberView({ key, status: "verified", ...value }))
      .catch((error) => {
        if (sequence !== memberRequest.current.sequence) return; // Late response for a superseded selection.
        setMemberView({
          key,
          status: "error",
          message: error instanceof ApiError ? `${error.code}: ${error.message}` : error instanceof Error ? error.message : "Unavailable.",
        });
      });
  }
  function download(view: MemberView) {
    if (!view.bytes || !view.fileName) return;
    const url = URL.createObjectURL(new Blob([view.bytes as BlobPart], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = view.fileName;
    link.click();
    URL.revokeObjectURL(url);
  }
  const rows = profileRows(schema, analysis.extension);
  const descriptor = Array.isArray(capabilities?.providers)
    ? capabilities.providers.find((provider: Data) => provider?.providerId === RTL_PROVIDER_ID)
    : undefined;
  const limitations: string[] = Array.isArray(descriptor?.limitations)
    ? descriptor.limitations.filter((item: unknown): item is string => typeof item === "string").slice(0, 16)
    : [];
  return (
    <section className="panel hardware-panel" aria-labelledby="hardware-panel-heading">
      <div className="section-heading">
        <div>
          <h3 id="hardware-panel-heading">Hardware verification · M55 + APB3 RTL reference</h3>
          <p>
            Fixed reference contract <code>{RTL_CONTRACT_REF}</code>. Static source is inspectable; execution needs a host-enrolled
            build applied here and a new backend preflight.
          </p>
        </div>
        <button className="button" disabled={inFlight} onClick={() => void doAction("Refreshing enrolled builds", async () => void (await refreshCapabilities()))}>
          <Icon name="refresh" />
          Refresh enrolled builds
        </button>
      </div>
      {status && (
        <p className={`hardware-status ${status.tone}`} role="status">
          {status.text}
        </p>
      )}
      {heldHere && (
        <div className="notice warning hardware-incomplete" role="alert">
          <Icon name="info" />
          <div>
            <strong>Source update incomplete; reload and compare</strong>
            <p>{heldHere.reason} No rollback or retry was attempted. Preflight and start stay paused in this client until reload.</p>
            <button className="button" onClick={() => void doAction("Loading current revision", reconcile)}>
              Reload and compare
            </button>
          </div>
        </div>
      )}
      {reconciliation?.projectId === project.projectId && !heldHere && (
        <section className="hardware-reconciliation" aria-labelledby="hardware-reconciliation-heading">
          <h4 id="hardware-reconciliation-heading">Reload comparison · revision {reconciliation.revision}</h4>
          <ul>
            {reconciliation.documents.map((item) => (
              <li key={item.documentId}>
                <code>{item.path}</code> · {RECONCILIATION_LABELS[item.outcome]}
              </li>
            ))}
          </ul>
          <p className="hint">Saves are per document. Apply again against the current revision to complete the same tuple, or choose another build.</p>
        </section>
      )}
      <div className="hardware-grid">
        <section aria-labelledby="hardware-source-heading">
          <h4 id="hardware-source-heading">Source status</h4>
          {analysis.tokens.length ? (
            <>
              <Badge tone="warning">{analysis.tokens.length} unresolved artifact token(s) · not runnable</Badge>
              <ul className="hardware-tokens">
                {analysis.tokens.map((item) => (
                  <li key={item.path + item.pointer}>
                    <code>{item.path}</code> <code>{item.pointer}</code> <span>{item.token}</span>
                  </li>
                ))}
              </ul>
            </>
          ) : (
            <Badge tone="neutral">No unresolved tokens · validation and admission still decide readiness</Badge>
          )}
          {analysis.recorded && !analysis.recorded.consistent && (
            <p className="hint">Deployment and Scenario name different artifact identities; backend admission refuses this mixed tuple.</p>
          )}
          {analysis.refusals.length > 0 && (
            <div className="hardware-refusals">
              <strong>Typed editing unavailable</strong>
              <ul>
                {analysis.refusals.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
              <p className="hint">The source is preserved exactly and stays editable in source mode.</p>
            </div>
          )}
          {templateError && <p className="hint">{templateError}</p>}
        </section>
        <section aria-labelledby="hardware-enrollment-heading">
          <h4 id="hardware-enrollment-heading">Host-enrolled builds</h4>
          {inventory.status !== "ready" || !builds.length ? (
            <div className="hardware-unenrolled" role="status">
              <strong>Reference bundle is not enrolled on this host</strong>
              <p>
                {inventory.status === "ready" ? "The provider reports an empty enrolled inventory." : inventory.reason} Diagnostic: <strong>{ENROLL_DIAGNOSTIC}</strong>.
                The host operator restarts Studio with the existing native launcher and explicit options, then selects Refresh enrolled builds:
              </p>
              <pre className="hardware-command">{ENROLL_COMMAND}</pre>
              <p className="hint">No upload, install, rebuild or trust-record request is available from the browser.</p>
            </div>
          ) : (
            <fieldset className="hardware-builds" disabled={inFlight}>
              <legend>Select one complete firmware/model/receipt tuple</legend>
              {builds.map((item) => (
                <label key={item.enrollmentId} className="hardware-build">
                  <input
                    type="radio"
                    name="hardware-build"
                    checked={effective.enrollmentId === item.enrollmentId}
                    onChange={() => setSelection((value) => ({ ...value, enrollmentId: item.enrollmentId, traceFormat: "none" }))}
                  />
                  <span>
                    <code>{item.enrollmentId.slice(0, 30)}…</code>
                    {builds.length === 1 && !effective.enrollmentId && <Badge tone="info">Suggested</Badge>}
                    {recovered?.enrollmentId === item.enrollmentId && <Badge tone="success">In source</Badge>}
                    <KeyValues
                      values={{
                        "Source revision": item.sourceRevision,
                        "RTL source identity": item.rtlSourceDigest,
                        Firmware: `${item.firmwareArtifact.sha256} · ${item.firmwareArtifact.sizeBytes} bytes`,
                        Model: `${item.modelArtifact.sha256} · ${item.modelArtifact.sizeBytes} bytes`,
                        "Build receipt": item.buildReceipt.sha256,
                        "Trace capability": item.traceCapability,
                      }}
                    />
                  </span>
                </label>
              ))}
              {recordedUnavailable && (
                <p className="hint">The identities recorded in source are not currently enrolled on this host. Select a current build explicitly.</p>
              )}
              <p className="hint">
                Installation <code>{inventory.installationDigest}</code> · enrollment set <code>{inventory.enrollmentSetDigest}</code>
              </p>
            </fieldset>
          )}
        </section>
      </div>
      {build && inventory.status === "ready" && (
        <section className="hardware-members" aria-labelledby="hardware-members-heading">
          <h4 id="hardware-members-heading">Pre-run inspection</h4>
          <div className="button-row">
            <button className="button" onClick={() => inspect("build-receipt")}>
              Inspect host-enrolled build receipt
            </button>
            <button className="button" onClick={() => inspect("source-provenance")}>
              Inspect source provenance
            </button>
          </div>
          {memberView && (
            <div className="hardware-member" role="region" aria-label={memberView.fileName || "Enrolled member"}>
              {memberView.status === "loading" ? (
                <p role="status">Reading the original enrolled bytes…</p>
              ) : memberView.status === "error" ? (
                <p className="hint" role="alert">
                  Unavailable: {memberView.message}
                </p>
              ) : (
                <>
                  <Badge tone="success">
                    {memberView.fileName === "build-receipt.json" ? "Host-enrolled build receipt" : "Source provenance"} · size and SHA-256 verified
                  </Badge>
                  <button className="small-button" onClick={() => download(memberView)}>
                    <Icon name="download" size={14} /> Download {memberView.fileName}
                  </button>
                  <pre className="hardware-member-source">{memberView.text}</pre>
                  <p className="hint">Inert evidence of host admission; it does not authorize execution or describe a run.</p>
                </>
              )}
            </div>
          )}
        </section>
      )}
      {limitations.length > 0 && (
        <section aria-labelledby="hardware-limitations-heading">
          <h4 id="hardware-limitations-heading">Reference limitations</h4>
          <ul className="hardware-limitations">
            {limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </section>
      )}
      <section aria-labelledby="hardware-contract-heading">
        <h4 id="hardware-contract-heading">Reference configuration</h4>
        <table className="data-table hardware-fields">
          <thead>
            <tr>
              <th scope="col">Field</th>
              <th scope="col">Value in source</th>
              <th scope="col">Authoring</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.field}>
                <th scope="row">
                  <code>{row.field}</code>
                </th>
                <td>
                  <code className="hardware-value">{display(row.value)}</code>
                </td>
                <td>
                  {row.field === "caseId" ? (
                    <label className="hardware-inline">
                      <select
                        aria-label="Reference case"
                        value={effective.caseId || ""}
                        disabled={inFlight}
                        onChange={(event) => setSelection((value) => ({ ...value, caseId: event.target.value as CaseId }))}
                      >
                        {!effective.caseId && <option value="">Select a case</option>}
                        {CASES.map((item) => (
                          <option key={item} value={item}>
                            {CASE_LABELS[item]}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : row.field === "trace" ? (
                    <label className="hardware-inline">
                      <select
                        aria-label="Trace mode"
                        value={effective.traceFormat || "none"}
                        disabled={inFlight}
                        onChange={(event) => setSelection((value) => ({ ...value, traceFormat: event.target.value as "none" | "vcd" }))}
                      >
                        <option value="none">No trace</option>
                        <option value="vcd" disabled={!traceChoices.includes("vcd")}>
                          Bounded VCD{traceChoices.includes("vcd") ? "" : " · not admitted on this host/build"}
                        </option>
                      </select>
                    </label>
                  ) : null}
                  <span className={`hardware-reason ${row.editable ? "editable" : ""}`}>{row.reason}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      <section className="hardware-preview" aria-labelledby="hardware-preview-heading">
        <h4 id="hardware-preview-heading">Apply enrolled build · preview</h4>
        {preview ? (
          <>
            <p>
              Case <strong>{effective.caseId}</strong> · IRQ0 {effective.caseId === "poll-and-irq" ? "connected" : "disconnected"} · trace{" "}
              <strong>{effective.traceFormat}</strong>. Deployment is saved first, then Scenario, each with the current revision. These are two separate
              per-document saves, not one transaction.
            </p>
            {preview.map((item) => (
              <details key={item.documentId} open={item.changed}>
                <summary>
                  <code>{item.path}</code> · {item.changed ? `${item.leaves.length} leaf change(s)` : "unchanged, not saved"}
                </summary>
                <ul className="hardware-changes">
                  {item.leaves.map((leaf) => (
                    <li key={leaf.pointer}>
                      <code>{leaf.pointer}</code>: <code>{display(leaf.from)}</code> → <code>{display(leaf.to)}</code>
                    </li>
                  ))}
                </ul>
              </details>
            ))}
          </>
        ) : (
          <p className="hint">{applyBlocked || previewError || "Select an enrolled build, case and trace to preview the exact source changes."}</p>
        )}
        <div className="form-actions">
          <button
            className="button primary"
            disabled={!!applyBlocked || !preview}
            aria-describedby="hardware-apply-reason"
            onClick={() => void doAction("Applying enrolled build", apply)}
          >
            Apply enrolled build
          </button>
        </div>
        <p id="hardware-apply-reason" className="hint">
          {applyBlocked || "Applying edits source only. Preflight then independently checks enrollment, bytes and installation identity."}
        </p>
      </section>
    </section>
  );
}

// Profile-driven field presentation: editability and reasons come from the admitted schema keywords.
function profileRows(schema: Data | null, extension: Data | undefined) {
  const properties: Data = isObject(schema?.properties) ? schema!.properties : {};
  const fields = Array.from(new Set([...Object.keys(properties), ...Object.keys(extension || {})]));
  return fields.map((field) => {
    const definition = properties[field];
    const value = extension?.[field];
    let reason: string,
      editable = false;
    if (!schema) reason = "Read-only: the admitted profile schema is unavailable in this session.";
    else if (!definition) reason = "Unknown profile content: preserved in source, never executed; it blocks admission.";
    else if (field === "caseId" && Array.isArray(definition.enum)) {
      editable = true;
      reason = `Editable: one of ${definition.enum.join(", ")}. Saved only through Apply enrolled build.`;
    } else if (field === "trace" && Array.isArray(definition.oneOf)) {
      editable = true;
      reason = "Editable among admitted trace modes; this host and build must both advertise VCD before it can be selected.";
    } else if (field === "irq") reason = "Line numbers are fixed by the profile; connected is derived from the selected case.";
    else if (["firmwareArtifact", "modelArtifact", "buildReceiptDigest"].includes(field))
      reason = "Read-only: set only from a host-enrolled build tuple, never typed or uploaded.";
    else if (Object.hasOwn(definition, "const")) reason = "Read-only: fixed by the admitted reference profile.";
    else reason = "Read-only: not editable in this reference contract.";
    return { field, value, editable, reason };
  });
}
