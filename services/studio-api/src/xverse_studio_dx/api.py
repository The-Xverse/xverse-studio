"""DX router (design.md 7.6; E-18 adds `GET /dx/identity`): fourteen endpoints on thirteen paths, installed into Studio's unchanged app.

`install_dx(app, ctx)` includes one APIRouter and moves the web catch-all `/{path:path}` back to the end.
Every route inherits Studio's boundary middleware (Host, exact Origin on mutations, session + CSRF under
`/api/`, body limit) and Problem handlers; the browser sign-in exchange lives outside `/api/`.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import importlib
import json
from pathlib import Path
import re
import secrets
import threading
import time

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

from xverse_studio.storage.core import Problem

from .local_client import SIGN_IN_PAGE, SIGN_IN_SCRIPT, SignInTokens, sha256_hex
from .provider import PROVIDER_ID
from .provider import dev_xdl
from .provider.adapter import LIMITATIONS, RenodeVerilatorDevProvider
from .provider.evidence import project_session, read_retained
from .provider.firmware import FirmwareStore, StoreReadError, ro_records
from .provider.policy import is_valid
from .provider.roots import list_roots

TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
CHALLENGE = re.compile(r"[0-9a-f]{64}")
FORMAL_LEDGER = ("platform-runtime", "renode.verilator", "owner-claims.json")
CATCH_ALL = "/{path:path}"


@dataclass
class DxContext:
    dev_binding: object | None
    local_client: object | None
    formal_disposable: bool
    socket_base: Path | None
    launcher_instance_id: str
    port: int
    data_root: Path | None = None
    credential_directory: Path | None = None
    formal_prior_claims_at_launch: int = 0
    sign_in: SignInTokens = field(default_factory=SignInTokens)

    @property
    def dev(self) -> RenodeVerilatorDevProvider | None:
        binding = self.dev_binding
        return binding if isinstance(binding, RenodeVerilatorDevProvider) else None


def formal_claims(data_root) -> int:
    """Read-only count of the formal ledger's claims (file format pinned by CN-06); absent -> 0."""
    path = Path(data_root).joinpath(*FORMAL_LEDGER)
    try:
        value = json.loads(path.read_bytes())
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        return 128
    claims = value.get("claims") if isinstance(value, dict) else None
    return min(len(claims), 128) if isinstance(claims, list) else 128


class Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class NewDxProject(Closed):
    name: str = Field(min_length=1, max_length=120)
    irqConnected: bool


class Source(Closed):
    commit: str | None = Field(pattern=r"^[0-9a-f]{40}$")
    dirty: bool | None
    dirtyDiffDigest: str | None = Field(pattern=r"^sha256:[0-9a-f]{64}$")


class Admission(Closed):
    sha256: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    sizeBytes: int = Field(ge=0, le=4294967295)
    hdkId: str = Field(min_length=1, max_length=63)
    hdkVersion: str = Field(min_length=1, max_length=32)
    source: Source


class Unreferenced(Closed):
    select: Literal["unreferenced"]
    keepNewest: int = Field(ge=0, le=64)
    includeInbox: bool


class Explicit(Closed):
    select: Literal["explicit"]
    admissionIds: list[str] = Field(min_length=1, max_length=128)
    includeInbox: Literal[False]


class Apply(Closed):
    fingerprint: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")


def _parse_object(raw: bytes, limit: int):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate key")
            result[key] = value
        return result

    if len(raw) > limit:
        raise ValueError("too large")
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs,
                       parse_constant=lambda _text: (_ for _ in ()).throw(ValueError("constant")))
    if not isinstance(value, dict):
        raise ValueError("not an object")
    return value


def _store_unavailable():
    return Problem("DX_STORE_UNAVAILABLE", "Studio's record store could not be read; retry shortly.", 503)


def _unavailable():
    return Problem("DX_UNAVAILABLE", "The developer lane is not enrolled or not available on this launcher.", 409)


def _qualification():
    try:
        module = importlib.import_module(__package__ + ".provider.qualification")
    except ModuleNotFoundError:
        return None
    return dict(module.PAUSE_QUALIFICATION)


def install_dx(app, ctx: DxContext):
    studio = app.state.studio
    store, projects, runs = studio.store, studio.projects, studio.runs
    data_root = Path(ctx.data_root or store.root)
    ctx.data_root = data_root
    dev = ctx.dev
    firmware = None
    if dev is not None:
        firmware = FirmwareStore(data_root, store, projects, policy=dev.policy, hdk=dev.enrollment.identity,
                                 pending_admission=dev.pending_admission)
        dev.attach_store(store, firmware)
    studio.dx = ctx
    project_lock = threading.Lock()
    router = APIRouter()

    def require_dev():
        if dev is None:
            raise _unavailable()
        return dev

    # -- status ---------------------------------------------------------------------------------

    @router.get("/api/v1/dx/status")
    def status():
        try:
            return _status()
        except StoreReadError:
            raise _store_unavailable() from None

    def _status():
        if ctx.local_client is not None:
            ctx.local_client.ensure_running()
        binding = ctx.dev_binding
        available = dev is not None
        code = None
        if binding is None:
            code = "DX_NOT_CONFIGURED"
        elif not available:
            blocked = (binding.descriptor().get("blockedReasons") or [{}])[0]
            code = blocked.get("code") or "RTL_DEV_INSTALLATION_UNAVAILABLE"
        owner_state, owner_code = dev.owner_state() if dev else (None, None)
        capacity = dev.capacity() if dev else None
        return {
            "schemaVersion": "xverse.dx-status/1.0", "available": available, "unavailableCode": code,
            "installationDigest": dev.enrollment.installation_digest if dev else None,
            "implementationDigest": dev.implementation_digest if dev else None,
            "ownerGeneration": dev.launcher_instance_id if dev else None,
            "runtimeRoot": {"name": dev.runtime_root.name, "createdAt": dev.runtime_root.created_at,
                            "roots": {"count": len(list_roots(data_root)), "keep": dev.policy.runtime_roots_keep}}
            if dev else None,
            "hdk": {"hdkId": dev.enrollment.identity.hdk_id, "version": dev.enrollment.identity.version,
                    "manifestDigest": dev.enrollment.identity.manifest_digest,
                    "modelSha256": dev.enrollment.identity.model_sha256, "hdkUri": dev.enrollment.identity.hdk_uri,
                    "modelUri": dev.enrollment.identity.model_uri} if dev else None,
            "policy": dev.policy.status() if dev else None,
            "socketBase": str(dev.socket_base) if dev else None,
            "sandbox": dev.sandbox_status if dev else None,
            "activeSessionRunId": getattr(dev._owner, "active_run_id", None) if dev else None,
            "devClaims": {key: capacity[key] for key in ("used", "remaining", "maximum")} if capacity else None,
            "ownerState": owner_state if owner_state in ("available", "fenced") else None,
            "ownerCode": owner_code if owner_state in ("available", "fenced") else None,
            "pauseQualification": _qualification() if dev else None,
            "strandedRuns": sum(1 for run in ro_records(store.dbpath, "run") if run.get("state") == "unknown"),
            "formalClaims": formal_claims(data_root),
            "formalPriorClaimsAtLaunch": ctx.formal_prior_claims_at_launch,
            "formalDataRoot": "disposable" if ctx.formal_disposable else "retained",
            "firmwareStore": firmware.status() if firmware else None,
            "localClient": {"enabled": ctx.local_client is not None,
                            "credentialDirectory": str(ctx.credential_directory) if ctx.local_client else None,
                            "browserSignIn": ctx.local_client is not None},
        }

    # -- projects ---------------------------------------------------------------------------------

    def _project_documents(project_id):
        project = projects.read(project_id)
        return project, projects.sources(project)

    # The dev-lane check runs as a dependency, i.e. before body validation (A1 first; review X4-11).
    @router.post("/api/v1/dx/projects", dependencies=[Depends(require_dev)])
    def create_project(body: NewDxProject, response: Response):
        binding = require_dev()
        with project_lock:
            same = [record for record in store.all("project") if record.get("name") == body.name]
            if len(same) > 1:
                raise Problem("DX_INPUTS_INVALID", "The project name is ambiguous.", 409)
            if same:
                project, documents = _project_documents(same[0]["projectId"])
                if not dev_xdl.is_dev_project(documents):
                    raise Problem("RTL_DEV_PROFILE_UNSUPPORTED", "A project with this name is not a developer project.",
                                  409)
                response.status_code = 200
            else:
                project = projects.create(body.name, documents=dev_xdl.documents(
                    hdk=binding.enrollment.identity, irq_connected=body.irqConnected),
                    provenance={"createdBy": "xverse-dx", "lane": "developer"})
                response.status_code = 201
        response.headers["ETag"] = f'"{project["revision"]}"'
        return project

    @router.put("/api/v1/dx/projects/{projectId}/inputs")
    async def put_inputs(projectId: str, request: Request, response: Response):
        try:
            body = _parse_object(await request.body(), 64 * 1024)
        except (ValueError, UnicodeDecodeError):
            raise Problem("DX_INPUTS_INVALID", "The inputs request is not a JSON object.", 422) from None
        if not is_valid(body, "cli-output.schema.json", "dxInputsRequest"):
            raise Problem("DX_INPUTS_INVALID", "The inputs request does not match dxInputsRequest.", 422)
        header = request.headers.get("if-match")
        try:
            expected = int(header.strip('"')) if header is not None else None
        except ValueError:
            raise Problem("REVISION_INVALID", "If-Match must identify the current numeric revision.") from None
        return _put_inputs(projectId, expected, body, response)

    def _put_inputs(project_id, expected, body, response):
        binding = require_dev()
        with project_lock:
            project, documents = _project_documents(project_id)
            if expected is None:
                raise Problem("REVISION_REQUIRED", "Supply If-Match with the current revision.", 428)
            if expected != project["revision"]:
                raise Problem("REVISION_CONFLICT", "Project changed; reload before saving.", 412,
                              currentRevision=project["revision"])
            if not dev_xdl.is_dev_project(documents):
                raise Problem("RTL_DEV_PROFILE_UNSUPPORTED", "The project is not a developer project.", 422)
            record = None
            if body.get("firmwareAdmissionId") is not None:
                try:
                    record = firmware.find(body["firmwareAdmissionId"])
                except StoreReadError:
                    raise _store_unavailable() from None
                if record is None or firmware.integrity(record) != "valid":
                    raise Problem("RTL_DEV_FIRMWARE_UNKNOWN", "The firmware admission is missing or its store copy "
                                  "is not intact.", 409)
            session = None
            if body.get("session") is not None:
                try:
                    session = dev_xdl.SessionInputs.from_wire(body["session"])
                except ValueError:
                    raise Problem("DX_INPUTS_INVALID", "The session inputs are invalid.", 422) from None
            hdk = binding.enrollment.identity if body.get("retargetHdk") else None
            try:
                updated = dev_xdl.apply_inputs(documents, firmware=dev_xdl.AdmissionRecord.from_record(record)
                                               if record else None, session=session, hdk=hdk)
            except (ValueError, KeyError):
                raise Problem("DX_INPUTS_INVALID", "The inputs cannot be applied to this project.", 422) from None
            if updated == documents:
                response.headers["ETag"] = f'"{project["revision"]}"'
                return project

            def transform(current):
                docs = current["documents"]
                for document_id, document in docs.items():
                    if document["path"] in updated and updated[document["path"]] != documents[document["path"]]:
                        docs[document_id] = {**document, "content": updated[document["path"]]}
                return docs

            result = projects.mutate(project_id, expected, transform, {"kind": "dx_inputs"})
        response.headers["ETag"] = f'"{result["revision"]}"'
        return result

    # -- firmware admission and retention ----------------------------------------------------------

    @router.post("/api/v1/dx/firmware-admissions", dependencies=[Depends(require_dev)])
    def admit(body: Admission, request: Request, response: Response):
        require_dev()
        record, status_code = firmware.admit(request.state.principal, request.headers.get("idempotency-key"),
                                             body.model_dump())
        response.status_code = status_code
        return record

    @router.get("/api/v1/dx/firmware-admissions/{admissionId}")
    def read_admission(admissionId: str):
        require_dev()
        return firmware.read(admissionId)

    @router.post("/api/v1/dx/firmware-retention/plans", status_code=201)
    async def plan(request: Request):
        require_dev()
        try:
            body = _parse_object(await request.body(), 64 * 1024)
            select = (Explicit if body.get("select") == "explicit" else Unreferenced).model_validate(body)
        except Exception:
            raise Problem("REQUEST_INVALID", "The retention plan request does not match the versioned schema.",
                          422) from None
        return firmware.plan(select.model_dump())

    @router.get("/api/v1/dx/firmware-retention/plans/{planId}")
    def read_plan(planId: str):
        require_dev()
        return firmware.read_plan(planId)

    @router.post("/api/v1/dx/firmware-retention/plans/{planId}/apply", status_code=202,
                 dependencies=[Depends(require_dev)])
    def apply(planId: str, body: Apply, request: Request):
        require_dev()
        return firmware.apply(request.state.principal, request.headers.get("idempotency-key"), planId,
                              body.fingerprint)

    # -- session projection ------------------------------------------------------------------------

    @router.get("/api/v1/dx/runs/{runId}/session")
    def session(runId: str):
        run = runs.read(runId)
        if run.get("providerId") != PROVIDER_ID:
            raise Problem("DX_SESSION_UNSUPPORTED", "This run is not a developer session.", 422)
        snapshot = store.get("snapshot", run["snapshotId"])
        identifier = run.get("dxFirmwareAdmissionId")
        admission = None
        if isinstance(identifier, str):
            try:
                found = ro_records(store.dbpath, "dxFirmwareAdmission", identifier) or ro_records(
                    store.dbpath, "dxFirmwareTombstone", identifier)
            except StoreReadError:
                raise _store_unavailable() from None
            admission = found[0] if found else None
        live = dev.dx_session_state(runId) if dev else None
        return project_session(run, snapshot, admission, live, read_retained(data_root, run),
                               limitations=LIMITATIONS, dispatch_code=dev.dispatch_refusal(runId) if dev else None)

    # -- browser sign-in ---------------------------------------------------------------------------

    @router.post("/api/v1/dx/browser-sign-in", status_code=201)
    def mint(request: Request):
        if ctx.local_client is None:
            raise Problem("NOT_FOUND", "The route or operation is unavailable.", 404)
        token, expires = ctx.sign_in.mint()
        return {"signInUrl": f"http://{ctx.local_client.host}/dx/sign-in#{token}", "expiresAt": expires}

    @router.get("/dx/identity", include_in_schema=False)
    def identity(challenge: str = ""):
        """Unauthenticated launcher identity proof (erratum E-18): the CLI verifies it before it sends the
        session cookie, so a process squatting on the port never receives a credential."""
        if ctx.local_client is None:
            raise Problem("NOT_FOUND", "The route or operation is unavailable.", 404)
        if not CHALLENGE.fullmatch(challenge):
            raise Problem("REQUEST_INVALID", "The challenge must be 64 lowercase hex digits.", 400)
        return {"schemaVersion": "xverse.dx-identity/1.0", "launcherInstanceId": ctx.local_client.launcher_instance_id,
                "proof": ctx.local_client.identity_proof(challenge)}

    @router.get("/dx/sign-in", include_in_schema=False)
    def sign_in_page():
        return HTMLResponse(SIGN_IN_PAGE)

    @router.get("/dx/sign-in.js", include_in_schema=False)
    def sign_in_script():
        return Response(SIGN_IN_SCRIPT, media_type="text/javascript")

    @router.post("/dx/sign-in", include_in_schema=False)
    async def sign_in(request: Request):
        def invalid():
            return Problem("DX_SIGN_IN_INVALID", "This sign-in link is invalid or expired.", 400)

        if ctx.local_client is None:
            raise invalid()
        if (request.headers.get("content-type") or "").split(";")[0].strip().lower() != "application/json":
            raise invalid()
        try:
            body = _parse_object(await request.body(), 1024)
        except (ValueError, UnicodeDecodeError):
            raise invalid() from None
        if set(body) != {"token"} or not isinstance(body["token"], str) or not TOKEN.fullmatch(body["token"]):
            raise invalid()
        if not ctx.sign_in.consume(body["token"]):
            raise invalid()
        session_token = secrets.token_urlsafe(32)
        store.put("session", sha256_hex(session_token),
                  {"csrfToken": secrets.token_urlsafe(32), "expiresAt": time.time() + 86400})
        response = Response(status_code=204)
        response.set_cookie("studio_session", session_token, httponly=True, samesite="strict", max_age=86400,
                            path="/")
        return response

    app.include_router(router)
    routes = app.router.routes
    catch_all = [route for route in routes if getattr(route, "path", None) == CATCH_ALL]
    for route in catch_all:
        routes.remove(route)
        routes.append(route)
    return app
