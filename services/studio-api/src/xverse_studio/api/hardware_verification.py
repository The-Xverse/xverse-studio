"""Additive read-only RTL hardware verification routes (platform 024 design section 10).

Authentication, Host/Origin policy and Problem diagnostics are the existing app boundary.
No route accepts a host path, starts a process, enrolls a build or mints a permit.
"""

import base64
import re

from fastapi import Path, Query, Request
from fastapi.responses import Response

from xverse_studio.api.app import ATTACHMENT_CSP
from xverse_studio.hardware_verification.models import (
    ARTIFACT_ID_PATTERN,
    DIGEST_PATTERN,
    ENROLLMENT_ID_PATTERN,
    ArtifactKind,
    EnrollmentArtifactResponse,
    HardwareResult,
)
from xverse_studio.hardware_verification.reader import (
    PROVIDER_ID,
    read_enrollment_artifact,
    read_hardware_artifact,
    read_hardware_result,
)

ENROLLMENT_ARTIFACT_ROUTE = (
    "/api/v1/providers/renode.verilator/enrollments/{enrollmentId}/artifacts/{artifactKind}"
)
HARDWARE_RESULT_ROUTE = "/api/v1/runs/{runId}/hardware-result"
HARDWARE_ARTIFACT_ROUTE = "/api/v1/runs/{runId}/hardware-artifacts/{artifactId}"
# STV-T007: the only response media types; each retained role has exactly one.
ARTIFACT_MEDIA_TYPES = ("application/json", "text/vnd.xverse.vcd")


def install_hardware_verification(app, runs):
    @app.get(ENROLLMENT_ARTIFACT_ROUTE, response_model=EnrollmentArtifactResponse)
    def enrollment_artifact(
        request: Request,
        enrollmentId: str = Path(pattern=ENROLLMENT_ID_PATTERN, max_length=79),
        artifactKind: ArtifactKind = Path(),
        enrollmentSetDigest: str = Query(pattern=DIGEST_PATTERN, max_length=71),
    ):
        """Original host-enrolled build receipt or source provenance; never executable bytes."""
        return read_enrollment_artifact(
            runs.installed_providers.get(PROVIDER_ID),
            enrollmentId,
            artifactKind,
            request.query_params.multi_items(),
        )

    @app.get(HARDWARE_RESULT_ROUTE, response_model=HardwareResult)
    def hardware_result(runId: str = Path(min_length=1, max_length=128)):
        """Read-only typed hardware projection (<=64 KiB) over the run's two retained Argus sources.

        404 when the run's provider has no admitted hardware result, 409 when a retained source
        names another run/plan/provider identity, 422 for an unsupported retained schema version.
        A supported run without retained capture returns 200 with capture/provenance/clocks null.
        """
        return read_hardware_result(runs, runId)

    @app.get(
        HARDWARE_ARTIFACT_ROUTE,
        response_class=Response,
        responses={200: {"description": "One verified original retained hardware artifact as an attachment "
                                        "(<= 8 MiB, fixed media type per role).",
                         "content": {media: {"schema": {"type": "string", "format": "binary"}}
                                     for media in ARTIFACT_MEDIA_TYPES}}},
    )
    def hardware_artifact(runId: str = Path(min_length=1, max_length=128),
                          artifactId: str = Path(pattern=ARTIFACT_ID_PATTERN, min_length=34, max_length=34)):
        """Bounded verified attachment resolved through the run's immutable hardware manifest.

        The opaque artifact ID never selects a filesystem path. Bytes are rechecked against the original
        size/SHA-256 and fixed type before any byte is returned: 404 unknown/missing, 409 changed or
        integrity-invalid, 413 over its bound. No preview, executable member, tool launch or host path.
        """
        data, media_type, name, sha256 = read_hardware_artifact(runs, runId, artifactId)
        digest = base64.b64encode(bytes.fromhex(sha256[len("sha256:"):])).decode("ascii")
        prefix = runId + "." if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", runId) else ""
        # Exact fixed media type: no charset parameter is appended to the VCD attachment.
        return Response(content=data, headers={
            "Content-Type": media_type,
            "Content-Disposition": f'attachment; filename="{prefix}{name}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": ATTACHMENT_CSP,
            "Content-Digest": f"sha-256=:{digest}:",
            "X-XVerse-Artifact-Id": artifactId,
        })

# ===================================================================================
# STV-T008 — inert normalized external import and typed functional comparison (M2).
# Kept as a separate installer so the shared route module only gains an appended block.
# ===================================================================================

IMPORTS_ROUTE = "/api/v1/hardware-evidence/imports"
COMPARISONS_ROUTE = "/api/v1/hardware-comparisons"


def _compact(value, status):
    """Compact UTF-8 JSON (the bytes whose size the closed contracts bound)."""
    from fastapi.responses import Response

    from xverse_studio.hardware_verification.exchange import C

    return Response(content=C(value), status_code=status, media_type="application/json")


def install_hardware_exchange(app, runs):
    from fastapi import Path, Query, Request

    from xverse_studio.hardware_verification.comparison import (
        HardwareComparisonRequest,
        HardwareComparisonView,
        HardwareComparisons,
    )
    from xverse_studio.hardware_verification.exchange import (
        DEFAULT_LIMIT,
        HardwareEvidenceImports,
        HardwareImportListPage,
        HardwareImportRequest,
        HardwareImportView,
    )

    imports = HardwareEvidenceImports(runs.store)
    comparisons = HardwareComparisons(runs.store, runs)

    def inline_body(model):
        # The strict raw-body request is a registered component (generated into the TypeScript contract).
        return {"requestBody": {"required": True, "content": {"application/json": {
                    "schema": {"$ref": "#/components/schemas/" + model.__name__}}}},
                "parameters": [{"name": "Idempotency-Key", "in": "header", "required": True,
                                "schema": {"type": "string", "minLength": 1, "maxLength": 128}}]}

    generated_openapi = app.openapi

    def openapi():
        """Register the request components that raw-body admission keeps out of FastAPI's own models."""
        cached = app.openapi_schema is not None
        schema = generated_openapi()
        if not cached:
            schemas = schema.setdefault("components", {}).setdefault("schemas", {})
            for model in (HardwareImportRequest, HardwareComparisonRequest):
                definition = model.model_json_schema(ref_template="#/components/schemas/{model}")
                definition.pop("$defs", None)
                schemas.setdefault(model.__name__, definition)
            app.openapi_schema = schema
        return schema

    app.openapi = openapi

    @app.post(IMPORTS_ROUTE, status_code=201, response_model=HardwareImportView,
              openapi_extra=inline_body(HardwareImportRequest))
    async def hardware_import(request: Request):
        """Inert bounded external JSON + original bytes import (Idempotency-Key required).

        Never parses a vendor grammar or executes imported content; the report stays an explicitly
        user-normalized, unattested assertion. 201 new, 200 identical retry with fresh current integrity.
        """
        from starlette.concurrency import run_in_threadpool

        body = await request.body()
        view, created = await run_in_threadpool(imports.create, request.state.principal,
                                                request.headers.get("idempotency-key"), body)
        return _compact(view, 201 if created else 200)

    @app.get(IMPORTS_ROUTE, response_model=HardwareImportListPage)
    def hardware_imports(cursor: str | None = Query(default=None, max_length=32),
                         limit: int = Query(default=DEFAULT_LIMIT)):
        """Newest-first bounded metadata page; each selected row's originals are freshly rechecked."""
        return _compact(imports.page(cursor, limit), 200)

    @app.get(IMPORTS_ROUTE + "/{bundleId}", response_model=HardwareImportView)
    def hardware_import_detail(bundleId: str = Path(min_length=1, max_length=64)):
        """Immutable original record plus freshly recomputed current integrity; never execution."""
        return _compact(imports.view(bundleId), 200)

    @app.post(COMPARISONS_ROUTE, status_code=201, response_model=HardwareComparisonView,
              openapi_extra=inline_body(HardwareComparisonRequest))
    async def hardware_comparison(request: Request):
        """Compare one run and one import under explicit phase mappings (Idempotency-Key required)."""
        from starlette.concurrency import run_in_threadpool

        body = await request.body()
        view, created = await run_in_threadpool(comparisons.create, request.state.principal,
                                                request.headers.get("idempotency-key"), body)
        return _compact(view, 201 if created else 200)

    @app.get(COMPARISONS_ROUTE + "/{comparisonId}", response_model=HardwareComparisonView)
    def hardware_comparison_detail(comparisonId: str = Path(min_length=1, max_length=128)):
        """Original decision plus a current projection rechecked against its original source pins."""
        return _compact(comparisons.view(comparisonId), 200)
