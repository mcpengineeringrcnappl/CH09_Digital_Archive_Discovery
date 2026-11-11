import pytest

from app.archive_pagination import CursorCodec, CursorError, cache_hints, catalogue_page


def records(count=37):
    return [{"record_id": f"ARC-E-{index:04d}", "workspace_id": "archive-east",
             "title": f"Synthetic record {index}", "creator": "Archive Fixture",
             "collection": "Northline Test Collection"} for index in range(1, count + 1)]


def test_keyset_pages_have_stable_order_without_duplicates_or_omissions():
    codec = CursorCodec("test-cursor-secret-that-is-at-least-32-bytes-long")
    all_ids = []
    cursor = None
    while True:
        page = catalogue_page(records(), "synthetic", "demo-researcher", "archive-east", 7, cursor, codec)
        assert page["ttlMs"] == 0
        assert page["cacheScope"] == "private"
        all_ids.extend(item["record_id"] for item in page["records"])
        if not page["nextCursor"]:
            break
        cursor = page["nextCursor"]
    assert len(all_ids) == 37
    assert len(set(all_ids)) == 37
    assert all_ids == sorted(all_ids)


def test_cursor_is_opaque_and_bound_to_actor_workspace_and_query():
    codec = CursorCodec("test-cursor-secret-that-is-at-least-32-bytes-long")
    first = catalogue_page(records(), "synthetic", "demo-researcher", "archive-east", 5, None, codec)
    cursor = first["nextCursor"]
    assert "ARC-E" not in cursor
    for actor, workspace, query in [
        ("demo-archivist", "archive-east", "synthetic"),
        ("demo-researcher", "archive-west", "synthetic"),
        ("demo-researcher", "archive-east", "weather"),
    ]:
        with pytest.raises(CursorError):
            codec.decode(cursor, actor, workspace, query)
    tampered = cursor[:-1] + ("A" if cursor[-1] != "A" else "B")
    with pytest.raises(CursorError):
        codec.decode(tampered, "demo-researcher", "archive-east", "synthetic")


def test_cursor_expiry_and_cache_hint_policy_are_enforced():
    now = [1000]
    codec = CursorCodec("test-cursor-secret-that-is-at-least-32-bytes-long", ttl_seconds=3,
                        clock=lambda: now[0])
    token = codec.encode("ARC-E-0005", "demo-researcher", "archive-east", "weather")
    now[0] = 1004
    with pytest.raises(CursorError, match="expired"):
        codec.decode(token, "demo-researcher", "archive-east", "weather")
    assert cache_hints() == {"ttlMs": 0, "cacheScope": "private"}
    assert cache_hints(30_000, "private", contains_user_data=True)["cacheScope"] == "private"
    with pytest.raises(ValueError, match="cannot use public"):
        cache_hints(1000, "public", contains_user_data=True)
    with pytest.raises(ValueError, match="ttlMs"):
        cache_hints(-1)
