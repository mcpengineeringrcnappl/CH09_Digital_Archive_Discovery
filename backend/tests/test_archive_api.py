from fastapi.testclient import TestClient

from app.archive_api import create_app


def auth(token="demo-researcher"):
    return {"Authorization": f"Bearer {token}"}


def test_api_pages_are_bounded_private_and_cursor_scoped():
    with TestClient(create_app()) as client:
        first = client.get("/api/v1/catalogue?workspace_id=archive-east&query=weather&limit=5", headers=auth())
        assert first.status_code == 200
        page1 = first.json()
        assert len(page1["records"]) <= 5
        assert page1["cacheScope"] == "private"
        assert page1["ttlMs"] == 0
        assert first.headers["cache-control"].startswith("private")
        assert page1["nextCursor"]

        second = client.get(f"/api/v1/catalogue?workspace_id=archive-east&query=weather&limit=5&cursor={page1['nextCursor']}",
                            headers=auth())
        assert second.status_code == 200
        ids1 = {item["record_id"] for item in page1["records"]}
        ids2 = {item["record_id"] for item in second.json()["records"]}
        assert ids1.isdisjoint(ids2)

        cross_workspace = client.get(f"/api/v1/catalogue?workspace_id=archive-west&query=weather&limit=5&cursor={page1['nextCursor']}",
                         headers=auth("demo-archivist"))
        assert cross_workspace.status_code == 422
        assert cross_workspace.json()["error"]["category"] == "invalid_cursor"

        changed_query = client.get(f"/api/v1/catalogue?workspace_id=archive-east&query=maps&limit=5&cursor={page1['nextCursor']}",
                                   headers=auth())
        assert changed_query.status_code == 422


def test_record_metadata_response_has_short_private_ttl():
    with TestClient(create_app()) as client:
        response = client.get("/api/v1/records/ARC-E-0001?workspace_id=archive-east", headers=auth())
        assert response.status_code == 200
        assert response.json()["cacheScope"] == "private"
        assert response.json()["ttlMs"] == 30000
        assert response.headers["cache-control"] == "private, max-age=30"
