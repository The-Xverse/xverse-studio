from __future__ import annotations
import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import hmac
import io
import json
from pathlib import Path
import secrets
import time
from types import SimpleNamespace
from typing import Annotated
import zipfile
from fastapi import FastAPI, Request, Response, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse, FileResponse
from starlette.exceptions import HTTPException
from starlette.concurrency import run_in_threadpool
from xverse_studio import __version__
from xverse_studio.api.models import *
from xverse_studio.providers.descriptors import ProviderPage
from xverse_studio.security.models import JsonObject
from xverse_studio.storage.core import Store, Problem, atomic, canonical, digest, uid
from xverse_studio.security.files import MAX_BYTES, check_text, diagnostic_location
from xverse_studio.security.session import matches_secret, valid_session
from xverse_studio.projects.service import Projects
from xverse_studio.runs.service import Runs, ACTIVE
from xverse_studio.providers.registry import (
    capabilities,
    capability_digest,
)
from xverse_studio.diagnostics import explain_preflight, explain_run
from xverse_studio.evidence.reader import read_journal
from xverse_studio.evidence.history_cache import HistoryCache
from xverse_studio.events import EventStreams
from xverse_studio.evidence.query import (
    HistoryQuery,
    ObservationQuery,
    project_evidence,
)
from xverse_studio.timeline import TimelineQuery, project_timeline, MAX_EVALUATIONS
from xverse_studio.platform_observability.views import PlatformQuery
from xverse_studio.xdl import XDLAdapter, XDLRejected, examples
from xverse_studio.lab.configuration import LabHostConfiguration
from xverse_studio.lab.probe_configuration import LabProbeConfiguration
from xverse_studio.lab import LabError


class EventStreamingResponse(StreamingResponse):
    """Release admission even if ASGI startup fails before iterator entry."""

    def __init__(self, content, *, release, **options):
        super().__init__(content, **options)
        self.release_subscription = release

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            self.release_subscription()


def revision(request):
    value = request.headers.get("if-match")
    if value is None:
        return None
    try:
        return int(value.strip('"'))
    except ValueError:
        raise Problem(
            "REVISION_INVALID", "If-Match must identify the current numeric revision."
        ) from None


def page(items, cursor, limit):
    try:
        offset = int(cursor or "0")
    except ValueError:
        raise Problem("CURSOR_INVALID", "The page cursor is invalid.") from None
    if offset < 0 or not 1 <= limit <= 200:
        raise Problem("LIMIT_EXCEEDED", "Choose a page of 1–200 records.")
    return {
        "items": items[offset : offset + limit],
        "nextCursor": str(offset + limit) if len(items) > offset + limit else None,
    }


DEFAULT_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
)
# STV-T007 (review T7-05): the closed set of route policies stricter than DEFAULT_CSP. A verified hardware
# artifact attachment may run no script, load nothing, be framed by nothing and render sandboxed.
ATTACHMENT_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; sandbox"
STRICTER_ROUTE_CSP = frozenset({ATTACHMENT_CSP})


def create_app(
    data_dir: Path,
    *,
    allowed_hosts=None,
    bootstrap_token=None,
    static_dir: Path | None = None,
    installed_providers=None,
    lab_host: LabHostConfiguration | None = None,
    lab_probe_host: LabProbeConfiguration | None = None,
):
    if lab_host is not None and not isinstance(lab_host, LabHostConfiguration):
        raise LabError('PROVIDER_CONFIG_INVALID')
    if lab_probe_host is not None and not isinstance(lab_probe_host, LabProbeConfiguration):
        raise LabError('PROBE_CONFIG_INVALID')
    store = Store(Path(data_dir))
    adapter = XDLAdapter()
    projects = Projects(store, adapter)
    runs = Runs(store, projects, adapter, installed_providers)
    event_streams = EventStreams(store, runs)
    history_cache = HistoryCache()
    hosts = allowed_hosts or ["127.0.0.1:8765", "localhost:8765"]
    token = bootstrap_token or secrets.token_urlsafe(32)
    bootstrap = {
        "digest": hashlib.sha256(token.encode()).hexdigest(),
        "expiresAt": time.time() + 300,
        "used": False,
    }
    atomic(
        store.root / "bootstrap.json",
        canonical(
            {
                "bootstrapToken": token,
                "expiresAt": bootstrap["expiresAt"],
                "instruction": "Enter this one-use token in the local Studio browser. It expires after five minutes.",
            }
        ).encode(),
    )
    try:
        (store.root / "bootstrap.json").chmod(0o600)
    except OSError:
        pass
    for run in store.all("run"):
        if run["state"] in ACTIVE:
            run["state"] = "reconciling"
            store.put("run", run["runId"], run)
            runs.read(run["runId"])

    @asynccontextmanager
    async def lifespan(app):
        async def campaigns_loop():
            while True:
                tick = getattr(app.state.studio, "campaign_tick", None)
                if tick:
                    try:
                        await asyncio.to_thread(tick)
                    except Exception:
                        # A scheduler failure never replays an uncertain dispatch. Its service retains child state.
                        app.state.studio.campaign_error = "CAMPAIGN_SCHEDULER_ERROR"
                await asyncio.sleep(0.5)

        scheduler = asyncio.create_task(campaigns_loop())
        try:
            yield
        finally:
            event_streams.close()
            scheduler.cancel()
            try:
                await scheduler
            except asyncio.CancelledError:
                pass
            await asyncio.to_thread(runs.shutdown)

    app = FastAPI(
        title="X-Verse Studio",
        version=__version__,
        openapi_url="/api/v1/openapi.json",
        docs_url=None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.studio = SimpleNamespace(
        store=store, projects=projects, runs=runs, adapter=adapter, events=event_streams
    )

    def secure_response(result, request):
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["X-Frame-Options"] = "DENY"
        # Only an explicitly allowlisted stricter policy (STRICTER_ROUTE_CSP) survives; anything else a
        # route sets, or nothing, is replaced by the default policy.
        if result.headers.get("Content-Security-Policy") not in STRICTER_ROUTE_CSP:
            result.headers["Content-Security-Policy"] = DEFAULT_CSP
        result.headers["X-Request-ID"] = request.state.requestId
        if request.url.path.startswith("/api/"):
            result.headers["Cache-Control"] = "no-store"
        return result

    def error(code, message, status, request, **details):
        return secure_response(JSONResponse(
            {
                "code": code,
                "message": message,
                "requestId": getattr(request.state, "requestId", uid("req-")),
                "retryable": False,
                **details,
            },
            status_code=status,
        ), request)

    @app.middleware("http")
    async def boundary(request, call_next):
        request.state.requestId = uid("req-")
        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        if host not in hosts or origin is not None and origin != "http://" + host:
            return error(
                "FORBIDDEN",
                "The request Host or Origin is not admitted for this local service.",
                403,
                request,
            )
        mutation = request.method not in ("GET", "HEAD", "OPTIONS")
        if mutation and origin != "http://" + host:
            return error(
                "FORBIDDEN", "Mutations require the exact local Origin.", 403, request
            )
        if request.url.path.startswith("/api/"):
            if request.headers.get("x-studio-contract-version", "1.0") != "1.0":
                return error(
                    "API_VERSION_INCOMPATIBLE",
                    "This service requires Studio HTTP contract 1.0.",
                    426,
                    request,
                )
            if not (request.url.path == "/api/v1/session" and request.method == "POST"):
                session_token = request.cookies.get("studio_session", "")
                try:
                    session = await run_in_threadpool(
                        store.get,
                        "session", hashlib.sha256(session_token.encode()).hexdigest()
                    )
                except (Problem, ValueError, TypeError, OverflowError):
                    return error(
                        "UNAUTHORIZED",
                        "Sign in using the native launcher bootstrap file.",
                        401,
                        request,
                    )
                if not valid_session(session, time.time()):
                    return error(
                        "UNAUTHORIZED",
                        "The local session expired or cannot be verified. Restart the native launcher to obtain a new bootstrap.",
                        401,
                        request,
                    )
                request.state.principal = "local-operator"
                request.state.session = session
                if mutation and not matches_secret(
                    request.headers.get("x-csrf-token", ""), session["csrfToken"]
                ):
                    return error(
                        "FORBIDDEN", "The CSRF token is invalid.", 403, request
                    )
        if mutation:
            chunks = []
            size = 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_BYTES:
                    return error(
                        "LIMIT_EXCEEDED", "Request byte limit exceeded.", 413, request
                    )
                chunks.append(chunk)
            request._body = b"".join(chunks)
        return secure_response(await call_next(request), request)

    @app.exception_handler(Problem)
    async def problem_handler(request, e):
        return error(e.code, e.message, e.status, request, **e.details)

    @app.exception_handler(XDLRejected)
    async def xdl_handler(request, e):
        return error(e.code, str(e), 422, request)

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, e):
        return error(
            "REQUEST_INVALID",
            "The request does not match the versioned schema.",
            422,
            request,
            diagnostics=[
                {
                    "code": "SCHEMA_INVALID",
                    "severity": "error",
                    "location": diagnostic_location(x["loc"]),
                    "message": x["msg"],
                }
                for x in e.errors()[:20]
            ],
        )

    @app.exception_handler(Exception)
    async def internal_handler(request, e):
        return error(
            "INTERNAL_ERROR",
            "The operation failed. Preserve inputs and use the request identifier for diagnosis.",
            500,
            request,
        )

    @app.exception_handler(HTTPException)
    async def http_handler(request, e):
        return error(
            "NOT_FOUND" if e.status_code == 404 else "HTTP_ERROR",
            "The route or operation is unavailable.",
            e.status_code,
            request,
        )

    @app.post("/api/v1/session")
    def login(body: Login, response: Response, request: Request):
        with store.lock:
            if (
                bootstrap["used"]
                or bootstrap["expiresAt"] < time.time()
                or not hmac.compare_digest(
                    hashlib.sha256(body.bootstrapToken.encode()).hexdigest(),
                    bootstrap["digest"],
                )
            ):
                raise Problem(
                    "UNAUTHORIZED",
                    "The bootstrap is invalid, expired or already used.",
                    401,
                )
            bootstrap["used"] = True
            (store.root / "bootstrap.json").unlink(missing_ok=True)
            session_token = secrets.token_urlsafe(32)
            session = {
                "csrfToken": secrets.token_urlsafe(32),
                "expiresAt": time.time() + 86400,
            }
            store.put(
                "session", hashlib.sha256(session_token.encode()).hexdigest(), session
            )
            response.set_cookie(
                "studio_session",
                session_token,
                httponly=True,
                samesite="strict",
                max_age=86400,
                path="/",
            )
            return session

    @app.get("/api/v1/session")
    def session(request: Request):
        return request.state.session

    @app.get("/api/v1/capabilities")
    def caps():
        return {**capabilities(), "providers": runs.provider_descriptors(), "capabilityDigest": runs.capability_digest(), 'labReservations': app.state.studio.lab_reservations.discovery(),
                'labProbes': app.state.studio.lab_probes.discovery(), 'localBindings': app.state.studio.local_bindings.discovery()}

    @app.get("/api/v1/providers", response_model=ProviderPage, response_model_exclude_unset=True)
    def providers():
        return {"items": runs.provider_descriptors(), "nextCursor": None}

    @app.get("/api/v1/projects")
    def list_projects(cursor: str | None = None, limit: int = 200):
        return page(
            [
                {k: v for k, v in p.items() if k not in ("documents", "manifest")}
                for p in store.all("project")
            ],
            cursor,
            limit,
        )

    @app.post("/api/v1/projects", status_code=201)
    def new_project(body: NewProject, response: Response):
        p = projects.create(body.name, body.blueprintRef)
        response.headers["ETag"] = f'"{p["revision"]}"'
        return p

    @app.get("/api/v1/projects/{projectId}")
    def get_project(projectId: str, response: Response):
        p = projects.read(projectId)
        response.headers["ETag"] = f'"{p["revision"]}"'
        return p

    @app.put("/api/v1/projects/{projectId}/documents/{documentId}")
    def put_document(
        projectId: str,
        documentId: str,
        body: Document,
        request: Request,
        response: Response,
    ):
        p = projects.save(
            projectId, documentId, revision(request), body.content, body.format
        )
        response.headers["ETag"] = f'"{p["revision"]}"'
        return p

    @app.put("/api/v1/projects/{projectId}/layout")
    def layout(projectId: str, body: Layout, request: Request):
        return projects.layout(
            projectId, revision(request), body.model_dump(exclude_none=True)
        )

    @app.post("/api/v1/projects/imports", status_code=201)
    def imports(body: Import):
        return projects.import_archive(body.archiveBase64)

    @app.get("/api/v1/projects/{projectId}/inspection")
    def inspection(projectId: str):
        # Declared dependencies, example scope and unresolved content; read-only, never executes.
        from xverse_studio.profiles import ProfileRegistry
        from xverse_studio.projects.inspection import inspect_project

        return inspect_project(projects.read(projectId), ProfileRegistry(adapter))

    @app.get("/api/v1/projects/{projectId}/graph")
    def graph(projectId: str):
        p = projects.read(projectId)
        result = adapter.project(projects.sources(p))
        result["revision"] = p["revision"]
        result["layout"] = p["layout"]
        return result

    @app.get("/api/v1/projects/{projectId}/connections")
    def connections(
        projectId: str,
        providerId: str = Query("studio.reference", max_length=128),
    ):
        from xverse_studio.connections import admit_connections

        p = projects.read(projectId)
        documents = projects.sources(p)
        # Converters and causality are admitted only under the selected provider's contracts.
        provider = next(
            (d for d in runs.provider_descriptors() if d["providerId"] == providerId), None
        )
        if provider is None:
            raise Problem(
                "PROVIDER_UNAVAILABLE", "No provider descriptor has this identity.", 404
            )
        return {
            **admit_connections(documents, adapter.validate(documents), provider),
            "revision": p["revision"],
        }

    @app.get("/api/v1/projects/{projectId}/presentation")
    def presentation(projectId: str):
        # Inert, sanitized domain terminology for the shared workflows; never semantics.
        from xverse_studio.profiles import ProfileRegistry
        from xverse_studio.profiles.presentation import effective_presentation

        p = projects.read(projectId)
        return {
            **effective_presentation(p, ProfileRegistry(adapter)),
            "revision": p["revision"],
        }

    @app.get("/api/v1/projects/{projectId}/communication")
    def communication(
        projectId: str, runId: str | None = Query(None, max_length=128)
    ):
        # Declared / resolved / observed projections; a run supplies its frozen inputs and evidence.
        from xverse_studio.connections.projections import project_communication

        p = projects.read(projectId)
        if runId is None:
            return {
                **project_communication(projects.sources(p)),
                "revision": p["revision"],
            }
        r = runs.read(runId)
        if r.get("projectId") != projectId:
            raise Problem("NOT_FOUND", "Run not found for this project.", 404)
        from xverse_studio.connections.projections import ProjectionUnavailable

        records, integrity = read_journal(runs.directory(runId), r)
        snapshot = store.get("snapshot", r["snapshotId"]) or {}
        try:
            report = project_communication(
                projects.sources(p),
                run=r,
                snapshot=snapshot,
                records=records,
                integrity=integrity,
            )
        except ProjectionUnavailable as error:
            raise Problem("SNAPSHOT_UNAVAILABLE", str(error), 409) from None
        return {**report, "revision": p["revision"]}

    @app.post("/api/v1/projects/{projectId}/validations")
    def validate(projectId: str, body: Selection):
        p = projects.read(projectId)
        if p["revision"] != body.revision:
            raise Problem(
                "REVISION_CONFLICT",
                "Validate the current revision.",
                412,
                currentRevision=p["revision"],
            )
        projects.assert_intact(p)
        return {**adapter.validate(projects.sources(p)), "revision": p["revision"]}

    @app.post("/api/v1/projects/{projectId}/compilations")
    def compile(projectId: str, body: Selection):
        p = projects.read(projectId)
        if p["revision"] != body.revision:
            raise Problem(
                "REVISION_CONFLICT",
                "Compile the current revision.",
                412,
                currentRevision=p["revision"],
            )
        projects.assert_intact(p)
        from xverse_studio.profiles import ProfileRegistry

        ProfileRegistry(adapter).validate_project(p)
        return {
            **runs.compilation(projects.sources(p), body.model_dump()),
            "revision": p["revision"],
        }

    @app.post("/api/v1/projects/{projectId}/edits")
    def edits(projectId: str, body: Edits, request: Request):
        from xverse_studio.xdl.edits import semantic_edits

        expected = revision(request)
        if expected != body.baseRevision:
            raise Problem(
                "REVISION_CONFLICT", "If-Match and baseRevision must agree.", 412
            )

        def change(p):
            by_path = {d["path"]: id for id, d in p["documents"].items()}
            commands = json.loads(canonical(body.edits))
            for c in commands:
                if c.get("documentId") in p["documents"]:
                    c["documentId"] = p["documents"][c["documentId"]]["path"]
            updated = semantic_edits(projects.sources(p), commands, adapter=projects.adapter)
            return {
                by_path.get(path, uid("doc-")): {
                    "path": path,
                    "content": content,
                    "format": "json" if path.endswith(".json") else "yaml",
                }
                for path, content in updated.items()
            }

        return projects.mutate(
            projectId,
            expected,
            change,
            {
                "kind": "semantic_edit",
                "edits": [str(e.get("kind")) for e in body.edits][:64],
            },
        )

    @app.get("/api/v1/projects/{projectId}/revisions")
    def revisions(
        projectId: str,
        before: Annotated[int | None, Query(ge=1)] = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
    ):
        return projects.history.list(projectId, before, limit)

    @app.post("/api/v1/projects/{projectId}/revisions/{targetRevision}/restore")
    def restore_revision(
        projectId: str, targetRevision: int, request: Request, response: Response
    ):
        p = projects.history.restore(projectId, revision(request), targetRevision)
        response.headers["ETag"] = f'"{p["revision"]}"'
        return p

    @app.post("/api/v1/projects/{projectId}/recoveries")
    def recover(projectId: str, body: Recovery, request: Request):
        expected = revision(request)
        if expected is None:
            raise Problem(
                "REVISION_REQUIRED", "Supply If-Match with the current revision.", 428
            )
        if expected != body.expectedRevision:
            raise Problem(
                "REVISION_CONFLICT", "If-Match and expectedRevision must agree.", 412
            )
        if (body.action == "restore_revision") != (body.revision is not None):
            raise Problem(
                "RECOVERY_ACTION_UNSUPPORTED",
                "Name a revision only when restoring a revision.",
            )
        return projects.history.recover(projectId, expected, body.action, body.revision)

    @app.get("/api/v1/projects/{projectId}/recoveries")
    def recoveries(projectId: str):
        return projects.history.recoveries(projectId)

    @app.get("/api/v1/projects/{projectId}/recoveries/{recoveryId}/preserved")
    def recovered_source(
        projectId: str,
        recoveryId: str,
        key: Annotated[str, Query(min_length=1, max_length=600)],
    ):
        return projects.history.recovered(projectId, recoveryId, key)

    @app.post("/api/v1/projects/{projectId}/preflights")
    def preflight(projectId: str, body: Selection):
        return runs.preflight(projectId, body.model_dump())

    @app.post("/api/v1/runs", status_code=202)
    def start(body: Start, request: Request):
        return runs.start(
            request.state.principal,
            request.headers.get("idempotency-key"),
            body.model_dump(),
        )

    @app.get("/api/v1/runs")
    def list_runs(
        projectId: str | None = None, cursor: str | None = None, limit: int = 200
    ):
        page([], cursor, limit)  # Refuse invalid paging before reconciliation.
        records = store.find("run", "projectId", projectId) if projectId else store.all("run")
        selected = page(records, cursor, limit)
        return {**selected, "items": [
            {k: v for k, v in runs.read(row["runId"]).items()
             if k not in ("pid", "createTime", "ownerDigest")}
            for row in selected["items"]
        ]}

    @app.get("/api/v1/runs/{runId}")
    def run(runId: str):
        return {
            k: v
            for k, v in runs.read(runId).items()
            if k not in ("pid", "createTime", "ownerDigest")
        }

    @app.get("/api/v1/runs/{runId}/snapshot")
    def frozen_snapshot(runId: str):
        run = store.get("run", runId)
        snapshot = store.get("snapshot", run["snapshotId"])
        runs.verify_snapshot(snapshot)
        return {"snapshot": snapshot, "integrity": "valid", "readOnly": True}

    @app.get("/api/v1/runs/{runId}/platform")
    def platform_view(runId: str, query: Annotated[PlatformQuery, Query()], request: Request):
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise Problem("PLATFORM_QUERY_INVALID", "Each platform selector may occur only once.")
        return runs.platform_view(runId, query)

    @app.get("/api/v1/runs/{runId}/timeline")
    def timeline(runId: str, query: Annotated[TimelineQuery, Query()], request: Request):
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise Problem("TIMELINE_QUERY_INVALID", "Each timeline selector may occur only once.")
        run = runs.read(runId)
        if query.snapshotId is not None and query.snapshotId != run["snapshotId"]:
            raise Problem("SNAPSHOT_SELECTION_MISMATCH", "Select this run's exact snapshot.", 409)
        snapshot = store.get("snapshot", run["snapshotId"])
        runs.verify_snapshot(snapshot)
        records, integrity = read_journal(runs.directory(runId), run)
        with store.tx() as db:
            observed = [json.loads(row[0]) for row in db.execute(
                "SELECT body FROM records WHERE kind='evaluation' AND json_extract(body, '$.runId')=? "
                "ORDER BY rowid DESC LIMIT ?", (runId, MAX_EVALUATIONS + 1))]
        return project_timeline(run, snapshot, records, integrity, observed[:MAX_EVALUATIONS], adapter, query,
                                evaluations_complete=len(observed) <= MAX_EVALUATIONS,
                                provider_clock=getattr(runs.installed_providers.get(run.get("providerId")), "timeline_context", None))

    @app.post("/api/v1/runs/{runId}/input/{action}")
    def runtime_input(runId: str, action: str, body: JsonObject, request: Request):
        return runs.input_request(runId, action, body, hashlib.sha256(request.state.session["csrfToken"].encode()).hexdigest())

    @app.post("/api/v1/runs/{runId}/commands", status_code=202)
    def command(runId: str, body: Command, request: Request):
        return runs.command(
            runId,
            request.state.principal,
            request.headers.get("idempotency-key"),
            body.model_dump(),
        )

    @app.get("/api/v1/operations/{operationId}")
    def operation(operationId: str, request: Request):
        with store.tx() as db:
            kind = db.execute("SELECT json_extract(body,'$.kind') FROM records WHERE kind='operation' AND id=?", (operationId,)).fetchone()
        if kind and kind[0] == 'lab_probe':
            from xverse_studio.api.advanced import _failure
            try:
                return app.state.studio.lab_probes.get_operation(operationId, owner=request.state.principal)
            except LabError as exc:
                _failure(exc)
        if kind and kind[0] in {'lab_reserve', 'lab_renew', 'lab_release', 'lab_reconcile'}:
            from xverse_studio.api.advanced import _failure
            try:
                return app.state.studio.lab_reservations.get_operation(operationId, owner=request.state.principal)
            except LabError as exc:
                _failure(exc)
        op = store.get("operation", operationId)
        if op.get("kind") == "rerun":
            app.state.studio.reruns.reconcile_operation(operationId)
        if op.get("runId"):
            runs.read(op["runId"])
        return store.get("operation", operationId)

    @app.get("/api/v1/runs/{runId}/evidence")
    def evidence(runId: str):
        r = runs.read(runId)
        records, integrity = read_journal(runs.directory(runId), r)
        return {
            "items": [
                {
                    "evidenceId": r.get("journalId", runId + ":reference-journal"),
                    "digest": r.get("journalDigest"),
                    "integrity": integrity,
                    "status": r["evidence"],
                    "recordCount": len(records),
                    "reader": r.get("journalReader", "studio.reference.hash-chain-v1"),
                    "evidenceScope": r.get("evidenceScope", "unknown"),
                }
            ],
            "nextCursor": None,
            "integrity": integrity,
            "status": r["evidence"],
        }

    @app.get("/api/v1/runs/{runId}/observations")
    def observations(
        runId: str,
        query: Annotated[ObservationQuery, Query()],
        request: Request,
    ):
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise Problem(
                "EVIDENCE_FILTER_INVALID", "Each evidence selector may occur only once."
            )
        r = runs.read(runId)
        records, integrity = read_journal(runs.directory(runId), r)
        return project_evidence(
            records,
            integrity,
            query,
            runId,
            "observations",
            evidence_scope=r.get("evidenceScope", "unknown"),
        )

    @app.get("/api/v1/runs/{runId}/history")
    def history(
        runId: str,
        query: Annotated[HistoryQuery, Query()],
        request: Request,
    ):
        if len(request.query_params.multi_items()) != len(request.query_params):
            raise Problem(
                "EVIDENCE_FILTER_INVALID", "Each evidence selector may occur only once."
            )
        r = runs.read(runId)
        records, integrity = read_journal(runs.directory(runId), r)
        return history_cache.project(records, integrity, query, r, runId)

    @app.get("/api/v1/runs/{runId}/diagnostics")
    def run_diagnostics(runId: str):
        r = runs.read(runId)
        records, integrity = read_journal(runs.directory(runId), r)
        try:
            configuration = store.get("snapshot", r["snapshotId"]).get("configuration")
        except Problem:
            configuration = None
        configuration = configuration or {}
        observer = configuration.get("observerRef")
        element_refs = configuration.get("elementRefs")
        return explain_run(
            r,
            records,
            integrity,
            expected_observers=[observer] if isinstance(observer, str) else [],
            operations=store.find("operation", "runId", runId),
            element_refs=[ref for ref in element_refs if isinstance(ref, str)]
            if isinstance(element_refs, list)
            else [],
        )

    @app.get("/api/v1/projects/{projectId}/preflights/{preflightId}/diagnostics")
    def preflight_diagnostics(projectId: str, preflightId: str):
        pf = store.get("preflight", preflightId)
        if store.get("snapshot", pf["snapshotId"]).get("projectId") != projectId:
            raise Problem("NOT_FOUND", "Requested record was not found.", 404)
        return explain_preflight(
            pf,
            current_revision=projects.read(projectId)["revision"],
            capability_digest=runs.capability_digest(),
        )

    @app.get("/api/v1/runs/{runId}/resync")
    def resynchronize(runId: str, request: Request):
        if request.query_params:
            raise Problem(
                "CURSOR_INVALID",
                "Recovery uses the unfiltered original stream watermark.",
            )
        return event_streams.resync(runId)

    @app.get("/api/v1/runs/{runId}/events")
    async def events(
        runId: str,
        request: Request,
        after: str | None = None,
        streamVersion: str = "1.0",
    ):
        if set(request.query_params) - {"after", "streamVersion"} or len(
            request.query_params.multi_items()
        ) != len(request.query_params):
            raise Problem(
                "CURSOR_INVALID", "Event selectors must be supported and unambiguous."
            )
        header = request.headers.get("last-event-id")
        if len(request.headers.getlist("last-event-id")) > 1 or (
            header is not None and after is not None and header != after
        ):
            raise Problem(
                "CURSOR_INVALID", "The query and Last-Event-ID cursors must agree."
            )
        cursor = after if after is not None else header
        if cursor is not None and (not cursor or len(cursor) > 2048):
            raise Problem(
                "CURSOR_INVALID", "The event cursor exceeds its supported shape."
            )
        lease = event_streams.reserve(runId)
        try:
            prepared = await asyncio.to_thread(
                event_streams.prepare, runId, cursor, streamVersion
            )
        except BaseException:
            event_streams.release(lease)
            raise
        return EventStreamingResponse(
            event_streams.iterate(runId, prepared, lease, request),
            release=lambda: event_streams.release(lease),
            media_type="text/event-stream",
            headers={
                "X-Accel-Buffering": "no",
                "Cache-Control": "no-store",
                "X-Studio-Stream-Version": streamVersion,
            },
        )

    from xverse_studio.api.composition import install_composition

    install_composition(app, store, projects, runs, adapter)
    from xverse_studio.api.reruns import install_reruns

    install_reruns(app, store, projects, runs, adapter)
    from xverse_studio.api.local_bindings import install_local_bindings

    install_local_bindings(app, store, revision)
    from xverse_studio.api.exchange import install_exchange

    install_exchange(app, store, projects, runs)
    from xverse_studio.api.evidence_exchange import install_evidence_exchange

    install_evidence_exchange(app, store, projects, runs)
    from xverse_studio.api.hardware_verification import install_hardware_verification

    install_hardware_verification(app, runs)
    from xverse_studio.api.hardware_verification import install_hardware_exchange

    install_hardware_exchange(app, runs)  # STV-T008 external import and typed comparison

    # Later feature facades are installed only when their implementations exist.
    from xverse_studio.api.advanced import install_advanced

    install_advanced(app, store, projects, runs, adapter, lab_host=lab_host, lab_probe_host=lab_probe_host)

    webroot = static_dir or Path(__file__).resolve().parents[5] / "apps/studio-web/dist"

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str):
        if path.startswith("api/"):
            raise Problem("NOT_FOUND", "This API version or route is unsupported.", 404)
        target = (webroot / path).resolve()
        if not target.is_relative_to(webroot.resolve()):
            raise Problem("NOT_FOUND", "File not found.", 404)
        if target.is_file():
            return FileResponse(target)
        if "." not in path and (webroot / "index.html").exists():
            return FileResponse(webroot / "index.html")
        raise Problem(
            "NOT_FOUND",
            "Build the frontend with npm run build before launching Studio.",
            404,
        )

    return app
