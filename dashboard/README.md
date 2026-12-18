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

- `static` (default): the precomputed JSON in `public/data/`. The deployed site uses this.
- `api`: the local FastAPI app at `VITE_API_URL`, added in Week 4 step 9.

## Why Vite 7 and `@rollup/wasm-node`

Windows Smart App Control blocks unsigned native `.node` binaries. Vite 8's
bundler (Rolldown) and Rollup's native build are both blocked, and Rolldown's
WebAssembly fallback can't resolve Windows paths. So this uses Vite 7 with
Rollup swapped for its official WebAssembly build through `overrides` in
`package.json`. esbuild, Tailwind and LightningCSS load normally. The same
setup builds on Vercel (Linux).
