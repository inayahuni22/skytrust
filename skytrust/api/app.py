"""
SkyTrust local API (Week 4, step 8). For local use only: the deployed demo is
static and reads the same JSON files straight from dashboard/public/data/.

    python -m uvicorn skytrust.api.app:app --reload        -> http://127.0.0.1:8000

Endpoints (same JSON as the static files, so the dashboard reads one shape):
  GET /api/health           is the API up, which schema, how many replays
  GET /api/results          results.json   (Results page)
  GET /api/map              map.json       (zones, receivers, routes for the map)
  GET /api/replays          replays/index.json
  GET /api/replays/{id}     one replay, looked up in the index
/api/live comes in step 9.

The API decides nothing. It serves files that scripts/export_dashboard.py wrote
with skytrust/serialize.py; every label and reason in them came from the checks
and the combiner. Files are read on each request (each is < 1 MB), so a fresh
export shows up without restarting the server.
"""

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from skytrust.serialize import EXPORT_DIR, SCHEMA, SchemaMismatch, read_export

# The Vite dev server (npm run dev) runs on another port, so the browser needs CORS.
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def create_app(data_dir=EXPORT_DIR):
    """Build the app. data_dir is a parameter so tests can point it at a temp folder."""
    app = FastAPI(title="SkyTrust API", version=str(SCHEMA),
                  description="Advisory trust labels for airspace traffic. Local use only.")
    app.add_middleware(CORSMiddleware, allow_origins=DEV_ORIGINS, allow_methods=["GET"])

    def load(rel_path):
        """Read one exported file; turn a missing or stale export into a clear HTTP error."""
        try:
            return read_export(rel_path, data_dir)
        except FileNotFoundError:
            raise HTTPException(503, f"{rel_path} not found: run scripts/export_dashboard.py")
        except SchemaMismatch as e:
            raise HTTPException(500, f"{e}: re-run scripts/export_dashboard.py")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "schema": SCHEMA, "replays": len(load("replays/index.json"))}

    @app.get("/api/results")
    def results():
        return load("results.json")

    @app.get("/api/map")
    def map_layers():
        return load("map.json")

    @app.get("/api/replays")
    def replays():
        return load("replays/index.json")

    @app.get("/api/replays/{replay_id}")
    def replay(replay_id: str):
        # Only ids listed in the index are served, so the URL can never name an
        # arbitrary file path (same rule as the dashboard's staticSource).
        entry = next((r for r in load("replays/index.json") if r["id"] == replay_id), None)
        if entry is None:
            raise HTTPException(404, f'No replay called "{replay_id}"')
        return load(entry["file"])

    return app


app = create_app()
