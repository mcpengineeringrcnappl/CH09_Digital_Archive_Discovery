import hashlib
import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .archive_domain import CAPABILITY_NAMES, IDENTITIES, WORKSPACES, authorize
from .archive_models import AppError


def now():
    return datetime.now(timezone.utc)


def fingerprint(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


class Store:
    def __init__(self, dsn: str):
        self.dsn = dsn

    @contextmanager
    def connect(self):
        with psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5) as db:
            yield db

    def ready(self):
        with self.connect() as db:
            db.execute("SELECT 1")

    def initialize(self):
        with self.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS archive_requests (
                    id TEXT PRIMARY KEY, actor TEXT NOT NULL, workspace_id TEXT NOT NULL,
                    status TEXT NOT NULL, query TEXT NOT NULL, result JSONB, error JSONB,
                    payload_hash TEXT NOT NULL, idempotency_key TEXT NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL, correlation_id TEXT NOT NULL,
                    UNIQUE(actor, workspace_id, idempotency_key)
                );
                CREATE TABLE IF NOT EXISTS archive_invocations (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    request_id TEXT NOT NULL REFERENCES archive_requests(id), actor TEXT NOT NULL,
                    workspace_id TEXT NOT NULL, invocation_id TEXT NOT NULL, method TEXT NOT NULL,
                    outcome TEXT NOT NULL, duration_ms INTEGER NOT NULL, protocol TEXT NOT NULL,
                    correlation_id TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS archive_audit (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, actor TEXT NOT NULL,
                    workspace_id TEXT NOT NULL, action TEXT NOT NULL, resource TEXT NOT NULL,
                    outcome TEXT NOT NULL, correlation_id TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL
                );
                CREATE TABLE IF NOT EXISTS archive_capability_policy (
                    workspace_id TEXT NOT NULL, capability TEXT NOT NULL, enabled BOOLEAN NOT NULL,
                    PRIMARY KEY(workspace_id, capability)
                );
                CREATE TABLE IF NOT EXISTS archive_feedback (
                    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                    request_id TEXT NOT NULL REFERENCES archive_requests(id), actor TEXT NOT NULL,
                    rating TEXT NOT NULL, reason TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL
                );
            """)
            with db.cursor() as cursor:
                cursor.executemany(
                    "INSERT INTO archive_capability_policy(workspace_id,capability,enabled) VALUES(%s,%s,TRUE) ON CONFLICT DO NOTHING",
                    [(workspace, capability) for workspace in WORKSPACES for capability in CAPABILITY_NAMES],
                )

    def guard(self, actor: str, workspace: str, capability: str | None = None):
        authorize(actor, workspace)
        if capability:
            with self.connect() as db:
                row = db.execute("SELECT enabled FROM archive_capability_policy WHERE workspace_id=%s AND capability=%s",
                                 (workspace, capability)).fetchone()
            if not row or not row["enabled"]:
                raise AppError("capability_disabled", "This archive capability is disabled by workspace policy.", 409)

    def audit(self, db, actor: str, workspace: str, action: str, resource: str,
              outcome: str, trace: str):
        db.execute("INSERT INTO archive_audit(actor,workspace_id,action,resource,outcome,correlation_id,created_at) VALUES(%s,%s,%s,%s,%s,%s,%s)",
                   (actor, workspace, action, resource, outcome, trace, now()))

    def create_request(self, actor: str, payload: dict, key: str, trace: str) -> tuple[str, bool]:
        workspace = payload["workspace_id"]
        authorize(actor, workspace)
        digest = fingerprint(payload)
        with self.connect() as db:
            old = db.execute("SELECT id,payload_hash FROM archive_requests WHERE actor=%s AND workspace_id=%s AND idempotency_key=%s",
                             (actor, workspace, key)).fetchone()
            if old:
                if old["payload_hash"] != digest:
                    raise AppError("conflict", "Idempotency key is bound to different archive search input.", 409)
                return old["id"], False
            request_id = uuid.uuid4().hex
            db.execute("INSERT INTO archive_requests(id,actor,workspace_id,status,query,payload_hash,idempotency_key,created_at,correlation_id) VALUES(%s,%s,%s,'processing',%s,%s,%s,%s,%s)",
                       (request_id, actor, workspace, payload.get("query", ""), digest, key, now(), trace))
        return request_id, True

    def finish(self, actor: str, workspace: str, request_id: str, trace: str, result=None, error=None):
        status = "failed" if error else "completed"
        with self.connect() as db:
            db.execute("UPDATE archive_requests SET status=%s,result=%s,error=%s WHERE id=%s AND actor=%s AND workspace_id=%s",
                       (status, Jsonb(result) if result is not None else None, Jsonb(error) if error else None, request_id, actor, workspace))
            self.audit(db, actor, workspace, "archive_search", request_id, status, trace)

    def request(self, actor: str, workspace: str, request_id: str) -> dict:
        self.guard(actor, workspace)
        with self.connect() as db:
            row = db.execute("SELECT id,actor,workspace_id,status,query,result,error,created_at,correlation_id FROM archive_requests WHERE id=%s AND actor=%s AND workspace_id=%s",
                             (request_id, actor, workspace)).fetchone()
            if not row:
                raise AppError("not_found", "Archive request is not available in this workspace.", 404)
            row["invocations"] = list(db.execute("SELECT invocation_id,method,outcome,duration_ms,protocol,correlation_id FROM archive_invocations WHERE request_id=%s AND actor=%s AND workspace_id=%s ORDER BY id",
                                                   (request_id, actor, workspace)))
            return row

    def record_invocation(self, request_id: str, actor: str, workspace: str, invocation_id: str,
                          method: str, outcome: str, duration: int, protocol: str, trace: str):
        with self.connect() as db:
            db.execute("INSERT INTO archive_invocations(request_id,actor,workspace_id,invocation_id,method,outcome,duration_ms,protocol,correlation_id) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                       (request_id, actor, workspace, invocation_id, method, outcome, duration, protocol, trace))

    def history(self, actor: str, workspace: str) -> dict:
        self.guard(actor, workspace)
        with self.connect() as db:
            requests = list(db.execute("SELECT id,query,status,created_at,correlation_id FROM archive_requests WHERE actor=%s AND workspace_id=%s ORDER BY created_at DESC LIMIT 50",
                                       (actor, workspace)))
            audit = list(db.execute("SELECT action,resource,outcome,correlation_id,created_at FROM archive_audit WHERE actor=%s AND workspace_id=%s ORDER BY id DESC LIMIT 50",
                                    (actor, workspace)))
        return {"requests": requests, "audit": audit}

    def feedback(self, request_id: str, actor: str, workspace: str, rating: str, reason: str):
        self.request(actor, workspace, request_id)
        with self.connect() as db:
            db.execute("INSERT INTO archive_feedback(request_id,actor,rating,reason,created_at) VALUES(%s,%s,%s,%s,%s)",
                       (request_id, actor, rating, reason, now()))

    def capabilities(self, workspace: str, include_disabled: bool = False) -> dict[str, bool]:
        with self.connect() as db:
            rows = db.execute("SELECT capability,enabled FROM archive_capability_policy WHERE workspace_id=%s", (workspace,))
            result = {row["capability"]: row["enabled"] for row in rows}
        return result if include_disabled else {key: value for key, value in result.items() if value}

    def set_capability(self, workspace: str, capability: str, enabled: bool, actor: str, trace: str):
        if actor != "demo-admin":
            raise AppError("permission_denied", "Capability administration requires the synthetic administrator.", 403)
        if capability not in CAPABILITY_NAMES:
            raise AppError("not_found", "Archive capability is not registered.", 404)
        with self.connect() as db:
            db.execute("UPDATE archive_capability_policy SET enabled=%s WHERE workspace_id=%s AND capability=%s",
                       (enabled, workspace, capability))
            self.audit(db, actor, workspace, "capability_policy", capability,
                       "enabled" if enabled else "disabled", trace)
