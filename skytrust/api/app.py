"""
SkyTrust local API (Week 4, step 8). For local use only: the deployed demo is
static and reads the same JSON files straight from dashboard/public/data/.

    python -m uvicorn skytrust.api.app:app --reload        -> http://127.0.0.1:8000

Live source (step 9), picked with environment variables before starting:
    SKYTRUST_LIVE=sim      (default) simulated drones in real time
    SKYTRUST_ATTACK=clone  optional, sim only: one injected attack (see skytrust/live.py)
    SKYTRUST_SEED=2002     optional, sim only: other traffic and attack draw
    SKYTRUST_LIVE=adsb     real aircraft from adsb.lol, polled every 180 s

Endpoints (same JSON as the static files, so the dashboard reads one shape):
  GET /api/health           is the API up, which schema, how many replays
  GET /api/results          results.json   (Results page)
  GET /api/map              map.json       (zones, receivers, routes for the map)
  GET /api/replays          replays/index.json
  GET /api/replays/{id}     one replay, looked up in the index
  GET /api/live?since=t     live reports newer than feed time t (skytrust/live.py);
                            omit since for the recent history. Same report shape.

The API decides nothing. It serves files that scripts/export_dashboard.py wrote
with skytrust/serialize.py; every label and reason in them came from the checks
and the combiner. Files are read on each request (each is < 1 MB), so a fresh
export shows up without restarting the server. Live reports are labelled by the
same Combiner and written with the same serialize.report_entry.
"""

import os
import threading

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from skytrust import live
from skytrust.serialize import EXPORT_DIR, SCHEMA, SchemaMismatch, read_export

# The Vite dev server (npm run dev) runs on another port, so the browser needs CORS.
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]


def create_app(data_dir=EXPORT_DIR, live_mode=None, attack=None, seed=None, feed=None):
    """Build the app. data_dir is a parameter so tests can point it at a temp folder.
    live_mode / attack / seed default to SKYTRUST_LIVE / SKYTRUST_ATTACK / SKYTRUST_SEED. feed: a ready
    live feed (tests pass one with a fake clock); otherwise it is built at the
    first /api/live request, so starting the app stays instant."""
    live_mode = live_mode or os.environ.get("SKYTRUST_LIVE", "sim").strip().lower()
    attack = attack or os.environ.get("SKYTRUST_ATTACK", "").strip().lower() or None
    seed = int(seed or os.environ.get("SKYTRUST_SEED") or live.SIM_SEED)
    live.check_config(live_mode, attack)          # a typo fails at startup, not mid-demo
    state = {"feed": feed}
    feed_lock = threading.Lock()

    def get_feed():
        with feed_lock:
            if state["feed"] is None:
                state["feed"] = live.make_feed(live_mode, attack, seed)
            return state["feed"]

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
        return {"status": "ok", "schema": SCHEMA, "replays": len(load("replays/index.json")),
                "live": live.describe(live_mode, attack, seed)}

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

    @app.get("/api/live")
    def live_reports(since: float | None = None):
        # since = the `now` of the previous response; reports are never older than
        # the feed's history window, so a long-idle tab cannot ask for everything.
        return get_feed().frame(since)

    return app


app = create_app()
