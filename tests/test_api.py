"""Tests for the local FastAPI app (skytrust/api/app.py)."""

import json

from fastapi.testclient import TestClient

from skytrust.api.app import app, create_app
from skytrust.serialize import EXPORT_DIR, SCHEMA

client = TestClient(app)    # serves the committed export in dashboard/public/data/


def on_disk(rel_path):
    return json.loads((EXPORT_DIR / rel_path).read_text(encoding="utf-8"))


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert {k: body[k] for k in ("status", "schema", "replays")} == {
        "status": "ok", "schema": SCHEMA, "replays": len(on_disk("replays/index.json"))}
    assert body["live"]["source"] in ("sim", "adsb")


def test_results_and_map_are_the_exported_files():
    assert client.get("/api/results").json() == on_disk("results.json")
    assert client.get("/api/map").json() == on_disk("map.json")


def test_replay_index_and_every_replay_match_the_files():
    index = client.get("/api/replays").json()
    assert index == on_disk("replays/index.json")
    assert len(index) == 10
    for entry in index:
        body = client.get(f"/api/replays/{entry['id']}").json()
        assert body == on_disk(entry["file"])
        assert body["id"] == entry["id"] and body["schema"] == SCHEMA


def test_unknown_replay_is_404():
    assert client.get("/api/replays/nope").status_code == 404


def test_url_cannot_reach_files_outside_the_index():
    # "map" and "index" are real files but not replay ids, so they must not be served
    for name in ["map", "index", "..%2Fresults"]:
        assert client.get(f"/api/replays/{name}").status_code == 404


def test_cors_allows_the_vite_dev_server():
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_missing_export_is_503(tmp_path):
    r = TestClient(create_app(tmp_path)).get("/api/results")
    assert r.status_code == 503 and "export_dashboard.py" in r.json()["detail"]


def test_stale_schema_is_refused(tmp_path):
    (tmp_path / "results.json").write_text(json.dumps({"schema": SCHEMA + 1}), encoding="utf-8")
    r = TestClient(create_app(tmp_path)).get("/api/results")
    assert r.status_code == 500 and "schema" in r.json()["detail"]
