# Digital Archive Discovery Architecture

```mermaid
flowchart LR
  U[Researcher / archivist] --> UI[React catalogue browser]
  UI --> API[FastAPI host / BFF]
  API --> AUTH[Bearer identity + workspace policy]
  API --> PAGER[Encrypted cursor codec + keyset paginator]
  PAGER --> DB[(PostgreSQL requests, invocations and audit)]
  API --> CACHE[Private cache hint policy]
  UI --> MCPCLIENT[Official MCP stdio client]
  MCPCLIENT --> SERVER[Archive MCP server]
  SERVER --> SEARCH[Catalogue search tool]
  SERVER --> RECORD[Record metadata tool]
  SERVER --> RESOURCE[Collection / record resources]
  SEARCH --> PAGER
  RECORD --> DOMAIN[Synthetic archive catalogue]
  RESOURCE --> DOMAIN
  PAGER --> RESULTS[Bounded page + opaque nextCursor]
  CACHE --> RESULTS
  RESULTS --> UI
```

The backend separates HTTP routes, cursor codec, pagination/domain logic, MCP adapter and PostgreSQL persistence. Catalogue order is stable by record ID, with keyset continuation rather than exposed offsets. AES-GCM cursors bind continuation to the authenticated principal, workspace, normalized query digest and expiry while keeping cursor payloads opaque and replica-safe when the encryption secret is shared.

Every catalogue and record page is re-authorized. Search/list responses use `ttlMs: 0` and private scope; metadata responses use a short private TTL. Public caching is not enabled for workspace-dependent results. Cache hints describe freshness and scope but do not invalidate cached content; production requires explicit invalidation/version semantics.

The MCP server exposes read-only catalogue search and record metadata tools, plus collection and record resources. Request IDs, invocation IDs, cursors and trace IDs remain distinct. All records and source metadata are synthetic. Production requires source-system ingestion, rights review, real archive authorization, retention/recovery, load tests and a versioned cache invalidation strategy.
