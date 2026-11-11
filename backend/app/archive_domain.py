from datetime import datetime, timezone

from .archive_models import AppError
from .archive_pagination import CursorCodec, CursorError, cache_hints, catalogue_page

LIVE_PROTOCOL_VERSION = "2026-07-28"

WORKSPACES = {
    "archive-east": {"id": "archive-east", "name": "Northline Digital Collections", "region": "Synthetic eastern archive workspace"},
    "archive-west": {"id": "archive-west", "name": "Westline Historical Records", "region": "Synthetic western archive workspace"},
}
IDENTITIES = {
    "demo-researcher": {"id": "researcher-01", "name": "Alex Morgan", "role": "researcher", "workspaces": ["archive-east"]},
    "demo-archivist": {"id": "archivist-01", "name": "Jordan Ellis", "role": "archivist", "workspaces": ["archive-east", "archive-west"]},
    "demo-preservation": {"id": "preservation-01", "name": "Riley Chen", "role": "digital preservation engineer", "workspaces": ["archive-east", "archive-west"]},
    "demo-admin": {"id": "admin-01", "name": "Taylor Quinn", "role": "administrator", "workspaces": list(WORKSPACES)},
}
COLLECTIONS = {
    "archive-east": {"collection_id": "COL-E-01", "title": "Northline Harbor and Climate Archive", "description": "Synthetic port, weather and community records.", "source": "archive://archive-east/collections/COL-E-01"},
    "archive-west": {"collection_id": "COL-W-02", "title": "Westline Oral History and Mapping Collection", "description": "Synthetic oral history, map and regional records.", "source": "archive://archive-west/collections/COL-W-02"},
}
SERIES = ["Harbor Weather Logs", "Community Oral Histories", "Regional Survey Maps", "Municipal Meeting Records", "Field Research Journals", "Local Broadcast Index"]
CREATORS = ["Northline Archive Project", "Community Records Office", "Regional Survey Team", "Open Collections Group"]
MEDIA_TYPES = ["text", "image", "audio", "map"]
RIGHTS = ["public-domain", "reading-room", "research-use"]
FIXTURE_UPDATED_AT = "2026-11-08T10:00:00Z"


def _build_records() -> list[dict]:
    records = []
    for number in range(1, 121):
        workspace = "archive-east" if number % 2 else "archive-west"
        sequence = (number + 1) // 2
        series_index = (sequence - 1) % len(SERIES)
        year = 1940 + ((sequence * 7) % 80)
        record_id = f"ARC-{ 'E' if workspace == 'archive-east' else 'W' }-{sequence:04d}"
        collection = COLLECTIONS[workspace]
        records.append({
            "record_id": record_id,
            "workspace_id": workspace,
            "collection_id": collection["collection_id"],
            "collection": collection["title"],
            "title": f"{SERIES[series_index]}: volume {sequence:03d}",
            "creator": CREATORS[(sequence - 1) % len(CREATORS)],
            "date_range": f"{year}-{min(year + 2, 2026)}",
            "media_type": MEDIA_TYPES[(sequence - 1) % len(MEDIA_TYPES)],
            "rights": RIGHTS[(sequence - 1) % len(RIGHTS)],
            "summary": f"Synthetic descriptive record {record_id} for {SERIES[series_index].lower()}.",
            "uri": f"archive://{workspace}/records/{record_id}",
            "updated_at": FIXTURE_UPDATED_AT,
        })
    return records


ARCHIVE_RECORDS = _build_records()
CAPABILITY_NAMES = {
    "catalogue_search": "tool", "record_metadata": "tool",
    "archive_collection": "resource", "archive_record": "resource",
    "guided_archive_discovery": "prompt",
}


def authorize(actor: str, workspace_id: str) -> dict:
    identity = IDENTITIES.get(actor)
    if not identity or workspace_id not in identity["workspaces"]:
        raise AppError("permission_denied", "This identity is not authorized for the selected archive workspace.", 403)
    return identity


def source(label: str, uri: str) -> dict:
    return {"provider": "synthetic-digital-archive", "label": label, "uri": uri,
            "updated_at": FIXTURE_UPDATED_AT, "classification": "synthetic"}


def search_catalogue(actor: str, workspace: str, query: str, limit: int,
                     cursor: str | None, codec: CursorCodec) -> dict:
    authorize(actor, workspace)
    try:
        result = catalogue_page(ARCHIVE_RECORDS, query, actor, workspace, limit, cursor, codec)
    except CursorError as error:
        raise AppError("invalid_cursor", str(error), 422) from error
    return {**result, "source": source("Synthetic archive catalogue", f"archive://{workspace}/catalogue"),
            "query": query, "consistency": "stable record_id keyset; pages are evaluated against the current fixture snapshot"}


def record_metadata(actor: str, workspace: str, record_id: str) -> dict:
    authorize(actor, workspace)
    record = next((item for item in ARCHIVE_RECORDS if item["record_id"] == record_id and item["workspace_id"] == workspace), None)
    if not record:
        raise AppError("not_found", "Archive record is not available in this workspace.", 404)
    return {"record": record, **cache_hints(ttl_ms=30_000, scope="private", contains_user_data=True),
            "source": source("Synthetic archive record metadata", record["uri"]),
            "cache_note": "Private to the authenticated workspace; re-authorize on every retrieval."}


def collection_record(actor: str, workspace: str, collection_id: str) -> dict:
    authorize(actor, workspace)
    collection = COLLECTIONS.get(workspace)
    if not collection or collection["collection_id"] != collection_id:
        raise AppError("not_found", "Archive collection is not available in this workspace.", 404)
    return {"collection": collection, **cache_hints(ttl_ms=0, scope="private", contains_user_data=True),
            "source": source("Synthetic archive collection", collection["source"])}


def archive_record(actor: str, workspace: str, record_id: str) -> dict:
    result = record_metadata(actor, workspace, record_id)
    return {**result, "captured_at": datetime.now(timezone.utc).isoformat()}
