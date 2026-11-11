import pytest

from app.archive_domain import ARCHIVE_RECORDS, authorize, collection_record, record_metadata, search_catalogue
from app.archive_models import AppError
from app.archive_pagination import CursorCodec


@pytest.fixture
def codec():
    return CursorCodec("archive-domain-test-secret-at-least-32-bytes")


def test_catalogue_search_pages_full_fixture_without_duplicates(codec):
    cursor = None
    seen = []
    while True:
        page = search_catalogue("demo-researcher", "archive-east", "weather", 3, cursor, codec)
        seen.extend(record["record_id"] for record in page["records"])
        assert page["cacheScope"] == "private"
        assert page["ttlMs"] == 0
        if page["nextCursor"] is None:
            break
        cursor = page["nextCursor"]
    assert len(seen) == len(set(seen))
    assert len(seen) > 3
    assert seen == sorted(seen)


def test_record_metadata_cache_is_private_and_workspace_scoped():
    record = next(item for item in ARCHIVE_RECORDS if item["workspace_id"] == "archive-east")
    result = record_metadata("demo-researcher", "archive-east", record["record_id"])
    assert result["cacheScope"] == "private"
    assert result["ttlMs"] == 30000
    with pytest.raises(AppError) as error:
        record_metadata("demo-archivist", "archive-west", record["record_id"])
    assert error.value.category == "not_found"
    assert collection_record("demo-archivist", "archive-east", "COL-E-01")["cacheScope"] == "private"


def test_workspace_authorization_is_explicit():
    assert authorize("demo-researcher", "archive-east")["role"] == "researcher"
    with pytest.raises(AppError) as error:
        authorize("demo-researcher", "archive-west")
    assert error.value.category == "permission_denied"
