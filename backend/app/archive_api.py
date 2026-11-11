import logging
import os
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .archive_adapter import MCPAdapter
from .archive_agent import ArchiveDiscoveryAgent
from .archive_domain import ARCHIVE_RECORDS, COLLECTIONS, IDENTITIES, LIVE_PROTOCOL_VERSION, WORKSPACES, authorize, record_metadata, search_catalogue
from .archive_models import AppError, ArchiveRequestInput, FeedbackInput
from .archive_pagination import CursorCodec, CursorError
from .archive_store import Store
from .archive_telemetry import Telemetry

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
LOGGER = logging.getLogger("archive.api")
BEARER = HTTPBearer(auto_error=False)


def create_app(store=None, adapter=None, agent=None, cursor_codec=None):
    store = store or Store(os.environ.get("DATABASE_URL", "postgresql://archive:archive@localhost/archive"))
    cursor_codec = cursor_codec or CursorCodec(os.environ["CURSOR_SIGNING_SECRET"])
    telemetry = Telemetry()
    adapter = adapter or MCPAdapter(store, telemetry)
    agent = agent or ArchiveDiscoveryAgent(adapter)

    @asynccontextmanager
    async def lifespan(_app):
        store.initialize()
        yield
        telemetry.shutdown()

    app = FastAPI(title="Digital Archive Discovery API", version="1.0.0",
                  description="Chapter 9 synthetic archive catalogue with encrypted opaque cursors, keyset pagination and private cache hints.",
                  lifespan=lifespan)
    app.state.store, app.state.adapter, app.state.agent = store, adapter, agent
    app.state.cursor_codec = cursor_codec

    def safe_error(error: AppError, request: Request):
        trace = getattr(request.state, "trace", uuid.uuid4().hex)
        LOGGER.warning("request_error category=%s status=%s trace=%s", error.category, error.status, trace)
        return JSONResponse({"error": {"category": error.category, "message": error.message,
                                        "retryable": error.retryable, "correlation_id": trace}},
                            status_code=error.status,
                            headers={"X-Correlation-ID": trace, "Cache-Control": "no-store"})

    @app.middleware("http")
    async def trace_and_write_policy(request: Request, call_next):
        request.state.trace = uuid.uuid4().hex
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            allowed = {"http://localhost:5182", "http://127.0.0.1:5182", "http://localhost:8009", "http://127.0.0.1:8009"}
            origin = request.headers.get("origin")
            if origin and origin not in allowed:
                return safe_error(AppError("permission_denied", "Unapproved browser origin.", 403), request)
            if request.headers.get("x-requested-with") != "digital-archive-discovery":
                return safe_error(AppError("permission_denied", "The archive-discovery mutation marker is required.", 403), request)
        started = time.monotonic()
        with telemetry.tracer.start_as_current_span("http.request") as span:
            context = span.get_span_context()
            if context.is_valid:
                request.state.trace = f"{context.trace_id:032x}"
            try:
                response = await call_next(request)
            except AppError as error:
                return safe_error(error, request)
            elapsed = round((time.monotonic() - started) * 1000)
            route = getattr(request.scope.get("route"), "path", "unmatched")
            span.set_attributes({"http.request.method": request.method, "http.route": route,
                                 "http.response.status_code": response.status_code})
            telemetry.record_request(route, request.method, response.status_code, elapsed)
            response.headers["X-Correlation-ID"] = request.state.trace
            response.headers.setdefault("Cache-Control", "no-store")
            return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, error: AppError):
        return safe_error(error, request)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, _error: RequestValidationError):
        return safe_error(AppError("validation", "Check the archive workspace, query, page limit and cursor.", 422), request)

    def principal(credentials: HTTPAuthorizationCredentials | None = Depends(BEARER)) -> str:
        token = credentials.credentials if credentials and credentials.scheme.lower() == "bearer" else None
        if token not in IDENTITIES:
            raise AppError("authentication_required", "Select a synthetic archive identity to continue.", 401)
        return token

    def identity(actor: str = Depends(principal)) -> str:
        return actor

    def write_header(value: str = Header(..., alias="X-Requested-With", description="Required mutation marker. Literal value digital-archive-discovery.")):
        return value

    @app.get("/api/v1/demo-identities", tags=["Identity"], summary="List synthetic archive identities")
    async def demo_identities():
        return {"identities": [{"token": token, **details} for token, details in IDENTITIES.items()],
                "mode": "Local synthetic picker only; not production authentication."}

    @app.get("/api/v1/session", tags=["Identity"], summary="Read the authenticated synthetic identity")
    async def session(actor: str = Depends(identity)):
        return IDENTITIES[actor]

    @app.get("/api/v1/workspaces", tags=["Archive context"], summary="List authorized archive workspaces")
    async def workspaces(actor: str = Depends(identity)):
        return {"workspaces": [WORKSPACES[key] for key in IDENTITIES[actor]["workspaces"]]}

    @app.get("/api/v1/collections", tags=["Archive context"], summary="List synthetic collections in an authorized workspace")
    async def collections(workspace_id: str, actor: str = Depends(identity)):
        authorize(actor, workspace_id)
        return {"collections": [COLLECTIONS[workspace_id]]}

    @app.get("/api/v1/capabilities", tags=["MCP"], summary="Discover tools, archive resources and prompt through the official SDK")
    async def capabilities(workspace_id: str, actor: str = Depends(identity)):
        authorize(actor, workspace_id)
        return {"capabilities": await adapter.catalogue(actor, workspace_id)}

    @app.get("/api/v1/catalogue", tags=["Catalogue"], summary="Read a bounded private catalogue page using an opaque cursor")
    async def catalogue(workspace_id: str, query: str = Query(default="", max_length=200),
                        limit: int = Query(default=10, ge=1, le=20), cursor: str | None = Query(default=None, max_length=512),
                        actor: str = Depends(identity)):
        authorize(actor, workspace_id)
        try:
            result = search_catalogue(actor, workspace_id, query, limit, cursor, cursor_codec)
        except CursorError as error:
            raise AppError("invalid_cursor", str(error), 422) from error
        return JSONResponse(result, headers={"Cache-Control": "private, max-age=0, no-cache"})

    @app.get("/api/v1/records/{record_id}", tags=["Catalogue"], summary="Read private archive record metadata with cache hints")
    async def record(record_id: str, workspace_id: str, actor: str = Depends(identity), response: Response = None):
        result = record_metadata(actor, workspace_id, record_id)
        if response is not None:
            response.headers["Cache-Control"] = "private, max-age=30"
        return result

    @app.get("/api/v1/resources/{resource_path:path}", tags=["MCP"], summary="Read an authorized archive collection or record resource")
    async def archive_resource(resource_path: str, workspace_id: str, actor: str = Depends(identity)):
        authorize(actor, workspace_id)
        return await adapter.read_resource(actor, workspace_id, f"archive://{workspace_id}/{resource_path}")

    @app.post("/api/v1/requests", tags=["Discovery"], summary="Create an idempotent MCP-backed archive search request")
    async def create_request(body: ArchiveRequestInput, request: Request,
                             idempotency_key: str = Header(min_length=8, max_length=100, alias="Idempotency-Key"),
                             actor: str = Depends(identity), _write_header: str = Depends(write_header)):
        authorize(actor, body.workspace_id)
        request_id, fresh = store.create_request(actor, body.model_dump(mode="json"), idempotency_key, request.state.trace)
        if fresh:
            try:
                result = await agent.run(actor, body.workspace_id, body.query, body.limit, body.cursor,
                                         request_id, request.state.trace)
                store.finish(actor, body.workspace_id, request_id, request.state.trace, result=result)
            except AppError as error:
                store.finish(actor, body.workspace_id, request_id, request.state.trace,
                             error={"category": error.category, "message": error.message, "retryable": error.retryable})
                raise
        return store.request(actor, body.workspace_id, request_id)

    @app.get("/api/v1/requests/{request_id}", tags=["Discovery"], summary="Read search request and MCP invocation provenance")
    async def request_detail(request_id: str, workspace_id: str, actor: str = Depends(identity)):
        return store.request(actor, workspace_id, request_id)

    @app.get("/api/v1/history", tags=["History"], summary="Read actor-scoped archive searches and audit events")
    async def history(workspace_id: str, actor: str = Depends(identity)):
        return store.history(actor, workspace_id)

    @app.post("/api/v1/requests/{request_id}/feedback", tags=["Feedback"], summary="Rate a search or flag incorrect/unsafe catalogue output")
    async def feedback(request_id: str, body: FeedbackInput, actor: str = Depends(identity),
                       _write_header: str = Depends(write_header)):
        if body.rating != "helpful" and not body.reason.strip():
            raise AppError("validation", "A reason is required for incorrect or unsafe feedback.", 422)
        store.feedback(request_id, actor, body.workspace_id, body.rating, body.reason)
        return {"status": "recorded"}

    @app.get("/api/v1/admin/capabilities", tags=["Administration"], summary="Inspect archive workspace capability policy")
    async def admin_capabilities(workspace_id: str, actor: str = Depends(identity)):
        if actor != "demo-admin":
            raise AppError("permission_denied", "Capability administration requires the synthetic administrator.", 403)
        authorize(actor, workspace_id)
        return {"capabilities": [{"name": name, "enabled": enabled}
                                  for name, enabled in store.capabilities(workspace_id, True).items()]}

    @app.patch("/api/v1/admin/capabilities/{capability_id}", tags=["Administration"], summary="Enable or disable an archive capability")
    async def set_capability(capability_id: str, workspace_id: str, enabled: bool, request: Request,
                             actor: str = Depends(identity), _write_header: str = Depends(write_header)):
        authorize(actor, workspace_id)
        store.set_capability(workspace_id, capability_id, enabled, actor, request.state.trace)
        return {"status": "updated"}

    @app.get("/api/v1/health", tags=["Operations"], summary="Check PostgreSQL readiness and MCP protocol version")
    async def health():
        store.ready()
        return {"status": "ready", "database_engine": "PostgreSQL", "protocol_version": LIVE_PROTOCOL_VERSION,
                "mcp_sdk": "2.3.0", "pagination": "encrypted-keyset-cursor", "mode": "synthetic-local-demo"}

    @app.get("/api/v1/telemetry", tags=["Operations"], summary="Read local HTTP/MCP counters as an administrator")
    async def metrics(actor: str = Depends(identity)):
        if actor != "demo-admin":
            raise AppError("permission_denied", "Telemetry inspection requires the synthetic administrator.", 403)
        return telemetry.snapshot()

    return app


app = create_app()
