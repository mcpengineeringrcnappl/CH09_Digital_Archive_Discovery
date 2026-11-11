# Digital Archive Discovery API

The live FastAPI contract is available in the [API Explorer](http://localhost:5182/api), [Swagger UI](http://localhost:5182/docs) and [OpenAPI JSON](http://localhost:5182/openapi.json). The direct backend is at `http://localhost:8009`.

Protected endpoints require `Authorization: Bearer <demo-token>`. Tokens are `demo-researcher`, `demo-archivist`, `demo-preservation` and `demo-admin`; they are local fixtures, not production authentication. Mutations also require `X-Requested-With: digital-archive-discovery`. Search requests require an `Idempotency-Key`.

## HTTP operations

| Method | Path | Purpose | Access |
|---|---|---|---|
| GET | `/api/v1/health` | PostgreSQL readiness and pagination/protocol metadata | Local health |
| GET | `/api/v1/demo-identities` | List synthetic identities and workspaces | Public local demo |
| GET | `/api/v1/session` | Resolve bearer identity | Authenticated |
| GET | `/api/v1/workspaces` | List authorized archive workspaces | Authenticated |
| GET | `/api/v1/collections?workspace_id=...` | List synthetic collections in a workspace | Authenticated, scoped |
| GET | `/api/v1/capabilities?workspace_id=...` | Discover live MCP tools, resources and prompt | Authenticated, live SDK session |
| GET | `/api/v1/catalogue?workspace_id=...&query=...&limit=...&cursor=...` | Bounded keyset-paginated catalogue search | Authenticated, scoped |
| GET | `/api/v1/records/{record_id}?workspace_id=...` | Read metadata with private TTL cache hints | Authenticated, scoped |
| GET | `/api/v1/resources/{resource_path}?workspace_id=...` | Read an archive collection or record resource | Authenticated, scoped |
| POST | `/api/v1/requests` | Run MCP-backed search and metadata workflow | Authenticated, scoped, idempotency key |
| GET | `/api/v1/requests/{request_id}?workspace_id=...` | Read search result and invocation provenance | Request owner/workspace |
| GET | `/api/v1/history?workspace_id=...` | Read actor-scoped searches and audit events | Authenticated, scoped |
| POST | `/api/v1/requests/{request_id}/feedback` | Record helpful, incorrect or unsafe feedback | Request owner/workspace |
| GET | `/api/v1/admin/capabilities?workspace_id=...` | Inspect workspace capability policy | Synthetic administrator |
| PATCH | `/api/v1/admin/capabilities/{capability_id}?workspace_id=...&enabled=...` | Enable/disable a registered capability | Synthetic administrator |
| GET | `/api/v1/telemetry` | Read local HTTP/MCP counters | Synthetic administrator |

## Catalogue pagination

`GET /api/v1/catalogue?workspace_id=archive-east&query=weather&limit=5` returns at most five records, stable by `record_id`, with `nextCursor`, `hasMore`, `ttlMs` and `cacheScope`. The first page omits `cursor`; continuation passes the returned token unchanged:

```json
{
	"records": [],
	"nextCursor": "encrypted-opaque-token",
	"hasMore": true,
	"pageSize": 5,
	"ttlMs": 0,
	"cacheScope": "private"
}
```

The token is AES-GCM encrypted, integrity-protected, bounded to 512 characters, expires after 15 minutes and binds the principal, workspace and normalized query digest. It contains no plaintext record ID or query text. Tampered, expired, changed-query, changed-principal and cross-workspace cursors fail with `invalid_cursor`. The server also re-authorizes every page.

The consistency model is keyset pagination against the current fixture catalogue snapshot, ordered by stable record ID. The fixture data is immutable; production ingestion would require a snapshot/version policy to define behavior during concurrent updates.

## Cache hints

Search pages return `ttlMs: 0`, `cacheScope: "private"` and `Cache-Control: private, max-age=0, no-cache`. Record metadata returns `ttlMs: 30000`, private scope and `Cache-Control: private, max-age=30`. Collections are private with zero TTL. No authorization-dependent result is public. A cache hint describes freshness/scope; it is not an invalidation mechanism.

## MCP capabilities

| Name | Type | Access | Behavior |
|---|---|---|---|
| `catalogue_search` | Tool | Read-only | Search bounded pages using opaque keyset cursors and cache hints |
| `record_metadata` | Tool | Read-only | Read a workspace-scoped record with private cache metadata |
| `archive://{workspace_id}/collections/{collection_id}` | Resource | Read-only | Return a scoped collection record |
| `archive://{workspace_id}/records/{record_id}` | Resource | Read-only | Return a scoped record and provenance |
| `guided_archive_discovery` | Prompt | Reviewed template | Guide bounded, rights-aware archive research |

Errors use `{ "error": { "category", "message", "retryable", "correlation_id" } }`. Credentials and raw stack traces are never returned.
