# Digital Archive Discovery

Chapter 9 implementation from the MCP Engineering PRDs. This synthetic archive browser demonstrates bounded catalogue pagination, encrypted opaque keyset cursors, authorization-bound continuation, private cache hints and provenance-aware record retrieval.

> All catalogue collections and records are synthetic. This learning application does not represent a production archive, verify copyright status or grant access to restricted material. Do not enter personal or confidential research data.

## Run with Docker Compose

Prerequisites: Docker Engine/Desktop with Compose v2 and network access for the initial image build. Create a private database password and cursor-encryption secret once:

```bash
python3 -c 'import os,secrets; fd=os.open(".env", os.O_WRONLY|os.O_CREAT|os.O_EXCL, 0o600); f=os.fdopen(fd,"w"); f.write("POSTGRES_PASSWORD="+secrets.token_urlsafe(32)+"\nCURSOR_SIGNING_SECRET="+secrets.token_urlsafe(48)+"\nARCHIVE_SUBNET=10.253.52.0/24\n"); f.close()'
docker compose up --build -d
docker compose ps
```

Keep the ignored `.env` for later starts; the command refuses to overwrite an existing credentials file. PostgreSQL persists in the `archive-data` volume. Published services bind to loopback.

| Surface | URL |
|---|---|
| Archive discovery workspace | <http://localhost:5182> |
| Search history | <http://localhost:5182/history> |
| API Explorer | <http://localhost:5182/api> |
| Swagger UI | <http://localhost:5182/docs> or <http://localhost:8009/docs> |
| Backend readiness | <http://localhost:8009/api/v1/health> |

Demo identities are `demo-researcher`, `demo-archivist`, `demo-preservation` and `demo-admin`. These fixtures are not production authentication.

```bash
docker compose logs --tail=80 backend
docker compose stop       # keeps .env and PostgreSQL volume
docker compose up -d      # resumes the same project
```

## Browse the catalogue

1. Select an archive workspace and enter a search term such as `weather`.
2. Set a page size, inspect the stable record-ID ordering and advance with **Next page**. The UI passes the opaque cursor unchanged.
3. Check `ttlMs` and `cacheScope` on each page. Search pages are private and uncached; record metadata uses a short private TTL.
4. Open a record to inspect the metadata resource, rights field, source URI and freshness.
5. Try a changed query, another identity or another workspace with an old cursor; the server rejects the continuation.
6. Browse the MCP capabilities, API Explorer, Swagger, search history and the seven-question Knowledge Base topics.

## Pagination and cache boundaries

The live client/server pair uses the official MCP Python SDK 2.3.0 and protocol `2026-07-28`. Pages use a stable keyset order by record ID and are bounded to 20 results. Cursor tokens are AES-GCM encrypted, integrity-protected, limited to 512 characters, expire after 15 minutes and bind the actor, workspace and normalized query digest. The server re-authorizes every page. Cursor payloads expose no raw record ID or query text.

Search/list results carry `ttlMs: 0` and `cacheScope: private`, with `Cache-Control: private, max-age=0, no-cache`. Record metadata carries `ttlMs: 30000` and private scope with a matching private HTTP cache header. No user/workspace-specific data is marked public. A TTL hint is not an invalidation mechanism.

## Implemented stack

| Technology | Role |
|---|---|
| Python 3.13, FastAPI, Pydantic | Typed search API, validation and generated OpenAPI/Swagger |
| Official MCP Python SDK 2.3.0 | Live stdio session, catalogue search, metadata tools, resources and prompt |
| AES-GCM opaque cursor codec | Stateless keyset continuation bound to query and authorization context |
| LangChain 1.x, LangGraph 1.x | Fixed, provenance-first archive discovery workflow |
| PostgreSQL 17, Psycopg 3 | Search requests, invocations, feedback and audit |
| OpenTelemetry SDK | Local HTTP/MCP spans, counters and latency; external export disabled |
| React 19, TypeScript, React Router, Vite, Lucide | Catalogue browser, record detail, history and learning UI |
| pytest, Vitest, Playwright | Cursor, cache, domain, MCP protocol, UI and browser conformance tests |
| Docker Compose, nginx | Isolated PostgreSQL, backend and static frontend |

Dependencies are pinned in [backend/requirements.lock](backend/requirements.lock) and [frontend/package-lock.json](frontend/package-lock.json). No external language model or telemetry exporter is used.

## API and MCP

See [docs/API.md](docs/API.md) for the UI/API contract, [docs/architecture.md](docs/architecture.md) for cursor/cache boundaries, and [docs/screenshots/index.md](docs/screenshots/index.md) for captures. The MCP catalogue tool and resource surfaces carry the same pagination and cache semantics as the REST browser.

## Tests

```bash
docker compose exec -T backend python -m pytest -q -p no:cacheprovider
cd frontend
npm ci
npm test
npm run build
npx playwright install chromium   # only if Playwright's browser is absent
npm run test:e2e
npm run screenshots              # requires the running Compose app
```

## Working screenshots

The [screenshot index](docs/screenshots/index.md) links 16 captures of catalogue pages, record metadata, cache hints, capabilities, learning topics and mobile views.

- [Archive browser](docs/screenshots/01-archive-browser.png)
- [Catalogue page one](docs/screenshots/02-catalogue-page-one.png)
- [Catalogue page two](docs/screenshots/03-catalogue-page-two.png)
- [Private record metadata](docs/screenshots/04-private-record-metadata.png)
- [MCP capabilities](docs/screenshots/05-mcp-capabilities.png)
- [Opaque cursor learning](docs/screenshots/07-opaque-cursors-learning.png)
- [Cache hints learning](docs/screenshots/08-cache-hints-learning.png)
- [Conformance learning](docs/screenshots/10-conformance-learning.png)
- [API Explorer](docs/screenshots/12-api-explorer.png)
- [Swagger UI](docs/screenshots/13-swagger.png)
- [Mobile layout](docs/screenshots/16-archive-mobile.png)

## Scope and limits

This folder implements Chapter 9 only. Chapters 1–8 have separate implementations; Chapters 10–45 remain pending individual projects. All archive records are synthetic. Production identity, source-system ingestion, rights review, preservation workflows, cache infrastructure, retention/recovery, load/SLO validation and formal conformance remain out of scope.
