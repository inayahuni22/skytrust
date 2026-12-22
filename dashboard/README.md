# SkyTrust dashboard

React + Vite + TypeScript + Tailwind. Reads the JSON that
`scripts/export_dashboard.py` writes to `public/data/`. It only displays
labels and reasons; every one of them is decided in Python.

## Run

```
cd dashboard
npm install
npm run dev       # http://localhost:5173
npm run build     # type-check + production build into dist/
npm run preview   # serve dist/ at http://localhost:4173
```

Pages are hash routes: `#/live`, `#/lab`, `#/alerts`, `#/results`, `#/about`.

## Data source

Build-time `VITE_DATA_SOURCE` (see `.env.example`):

- `static` (default): the precomputed JSON in `public/data/`. The deployed site uses this;
  leave `VITE_DATA_SOURCE` unset on Vercel. A static build contains no API client code.
- `api`: the local FastAPI app at `VITE_API_URL` (default `http://localhost:8000`). Same
  pages, plus a live feed on the Live map (`GET /api/live`, polled every 2 s). Which live
  source runs is set on the API side: `SKYTRUST_LIVE=sim` (default, optional
  `SKYTRUST_ATTACK=<type>`, `SKYTRUST_SEED=<n>`) or `SKYTRUST_LIVE=adsb` (adsb.lol, every 180 s).
  The top bar shows the active one.

Local api mode, two PowerShell terminals from the project root:

```
# 1: API (live sim with an injected clone attack; drop the attack line for clean traffic)
$env:SKYTRUST_LIVE="sim"; $env:SKYTRUST_ATTACK="clone"
python -m uvicorn skytrust.api.app:app --reload

# 2: dashboard against the API
cd dashboard
$env:VITE_DATA_SOURCE="api"; $env:VITE_API_URL="http://localhost:8000"
npm run dev       # http://localhost:5173/#/live
```

## Why Vite 7 and `@rollup/wasm-node`

Windows Smart App Control blocks unsigned native `.node` binaries. Vite 8's
bundler (Rolldown) and Rollup's native build are both blocked, and Rolldown's
WebAssembly fallback can't resolve Windows paths. So this uses Vite 7 with
Rollup swapped for its official WebAssembly build through `overrides` in
`package.json`. esbuild, Tailwind and LightningCSS load normally. The same
setup builds on Vercel (Linux).
