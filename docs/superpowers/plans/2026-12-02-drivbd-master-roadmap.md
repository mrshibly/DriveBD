# DrivBD Master Architecture & Build Plan

> **For agentic workers:** This document defines the end-to-end architecture, repository layout, subsystem boundaries, and milestone sequence for **DrivBD**. Each subsystem has (or will have) its own bite-sized TDD implementation plan under `docs/superpowers/plans/`. Start with [`2026-12-02-m1-beamng-pipeline.md`](./2026-12-02-m1-beamng-pipeline.md).

**Goal:** Build a free, open-source web application where users draw a road or area in Bangladesh and receive a ready-to-drive map zip for BeamNG.drive (v1) and Assetto Corsa (Phase 2).

**Architecture:** Three decoupled subsystems communicating over a shared Postgres job table + S3-compatible object storage (Cloudflare R2):
1. **Build Worker (`worker/`)** — Python CLI & queue consumer that fetches OSM, Copernicus GLO-30 DEM, and ESA WorldCover data, builds smoothed road graphs and extruded 3D meshes, exports a valid BeamNG.drive level folder, and packages a `<= 500 MB` zip.
2. **Backend API (`api/`)** — Python FastAPI service handling auth (magic link / Google), rate limits, size-cap validation, job submission/status, problem reports, 30-day retention cleanup, and Resend email notifications.
3. **Web Frontend (`web/`)** — React + TypeScript + MapLibre GL JS mobile-first UI with Nominatim search (Bangladesh-biased), road/area drawing, live size-cap validation, build options, job progress, and download/install guide.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, PostgreSQL (Supabase/Neon), Redis (or Postgres `SKIP LOCKED` queue), `osmnx`/`osmium`, `rasterio`, `shapely`, `numpy`, `trimesh`, React, TypeScript, Vite, MapLibre GL JS, Cloudflare R2, Resend.

## Global Constraints (from PRD)

- Max road length: `15 km`
- Max area: `6 km x 6 km (36 km²)`
- Road corridor half-width: default `300 m`, range `100 m` to `500 m`
- Builds per user per day: `2` (failed builds retry once automatically; permanent failures do not count against daily limit)
- Global concurrent builds: `2` (remaining jobs queue)
- Map retention: `30 days` (auto-deleted after 30 days)
- Max zip size: `500 MB`
- Map name: `[A-Za-z0-9_]+` (locked after build)
- Attribution: OpenStreetMap contributors (ODbL), Copernicus GLO-30 DEM, ESA WorldCover (CC BY 4.0)
- Target build time: `< 20 minutes` for a typical `5 km` road

---

## Repository Structure

```text
DriveBD/
├── docs/
│   └── superpowers/plans/
│       ├── 2026-12-02-drivbd-master-roadmap.md
│       └── 2026-12-02-m1-beamng-pipeline.md
├── shared/                        # Shared JSON schemas / constants (limits, job payload)
│   └── job_schema.json
├── worker/                        # Subsystem 1: Python Map Build Pipeline (M0 & M1)
│   ├── pyproject.toml
│   ├── src/drivbd_worker/
│   │   ├── __init__.py
│   │   ├── config.py              # Constants, BD road defaults, limits
│   │   ├── geometry.py            # GeoJSON validation, UTM projection, bbox/corridor
│   │   ├── osm_fetch.py           # Overpass / Geofabrik OSM extraction
│   │   ├── dem_fetch.py           # Copernicus GLO-30 DEM fetch, crop, 16-bit heightmap
│   │   ├── landcover_fetch.py     # ESA WorldCover fetch & terrain material masks
│   │   ├── road_processor.py      # Road graph, BD lane/width defaults, elevation smoothing
│   │   ├── mesh_generator.py      # Extruded buildings, roofs, trees, poles, guardrails
│   │   ├── beamng_exporter.py     # BeamNG level folder writer (info.json, items, terrain)
│   │   ├── packager.py            # Zip packaging + 500 MB cap enforcement
│   │   ├── cli.py                 # Standalone CLI for M0/M1 local builds
│   │   └── queue_runner.py        # Polls Postgres/Redis queue, runs pipeline, uploads to R2
│   └── tests/
├── api/                           # Subsystem 2: FastAPI Backend (M2 & M3)
│   ├── pyproject.toml
│   ├── src/drivbd_api/
│   │   ├── main.py                # FastAPI app, CORS, healthcheck
│   │   ├── db.py                  # Postgres connection & migrations
│   │   ├── auth.py                # Email magic-link / Google JWT verification
│   │   ├── limits.py              # 2/day user quota, 15 km / 36 km² validation
│   │   ├── routes/
│   │   │   ├── jobs.py            # POST /jobs, GET /jobs, GET /jobs/{id}, DELETE /jobs/{id}
│   │   │   ├── reports.py         # POST /reports (up to 4 screenshots -> R2)
│   │   │   └── curated.py         # GET /curated (5 pre-built Bangladesh maps)
│   │   ├── storage.py             # Presigned R2 upload/download URLs & 30-day cleanup
│   │   └── notifications.py       # Resend email notifications on build complete/fail
│   └── tests/
└── web/                           # Subsystem 3: React + MapLibre Frontend (M2, M3, M4)
    ├── package.json
    ├── src/
    │   ├── components/
    │   │   ├── MapCanvas.tsx      # MapLibre GL JS + road/area drawing + OSM attribution
    │   │   ├── PlaceSearch.tsx    # Nominatim geocoder biased to countrycodes=bd
    │   │   ├── BuildOptions.tsx   # Map name, corridor width, feature toggles, game target
    │   │   ├── JobStatusList.tsx  # Progress, download zip, install guide, delete
    │   │   └── ReportModal.tsx    # Problem report form + screenshot upload
    │   ├── lib/
    │   │   ├── geometry.ts        # Client-side length (km) & area (km²) calculation
    │   │   └── api.ts             # Typed API client
    │   └── i18n/                  # English (v1) + Bangla (M4)
    └── tests/
```

---

## Cross-Subsystem Data Contracts

### 1. Build Job Payload (`BuildJobRequest`)

Submitted by `web/`, validated by `api/`, and executed by `worker/`:

```json
{
  "map_name": "hatirjheel_loop",
  "mode": "road",
  "corridor_half_width_m": 300,
  "geometry": {
    "type": "LineString",
    "coordinates": [[90.398, 23.750], [90.415, 23.760]]
  },
  "options": {
    "buildings": true,
    "trees": true,
    "guardrails": true,
    "street_lights": true,
    "utility_poles": true,
    "road_markings": true
  },
  "terrain_source": "copernicus_glo30",
  "game_target": "beamng"
}
```

### 2. Job Lifecycle States

`queued` → `running` (with `progress_step`: `osm`, `dem`, `landcover`, `roads`, `meshes`, `export`, `package`, `upload`) → `completed` | `retrying` → `failed`

---

## Milestone Execution Roadmap

### Milestone 0: Proof of Concept (Week 1–2)
- Confirm target BeamNG.drive version and inspect an official small level folder structure (`info.json`, `main.level.json`, `art/`, `main/MissionGroup/`).
- Implement `worker/` geometry + DEM + OSM + BeamNG exporter for a single 3 km Dhaka road (e.g., Hatirjheel or Airport Road) via CLI.
- **Gate:** Load generated zip in BeamNG.drive and drive end-to-end without manual file edits.

### Milestone 1: Core Automated Pipeline (Week 3–6)
- Complete all modules in [`2026-12-02-m1-beamng-pipeline.md`](./2026-12-02-m1-beamng-pipeline.md):
  - Corridor & polygon support (`15 km` / `36 km²` caps)
  - Copernicus GLO-30 DEM + 16-bit heightmap + bridge/embankment road smoothing
  - ESA WorldCover terrain material masks
  - Extruded buildings (2–4 floor BD urban defaults), simple roofs, trees, poles, guardrails
  - Zip packager enforcing `<= 500 MB`
- **Gate:** Automated integration test builds 3 diverse Bangladesh areas (urban Dhaka, highway, rural) cleanly.

### Milestone 2: Web App MVP (Week 7–9)
- **Backend (`api/`):** FastAPI + Postgres schema (`users`, `jobs`, `reports`), job queue endpoint, R2 presigned download URLs, Resend email on completion, `queue_runner.py` worker loop (concurrency cap = 2).
- **Frontend (`web/`):** MapLibre GL JS drawing UI (Road polyline with 100–500 m slider, Area polygon, Undo/Reverse/Clear), Nominatim search biased to `bd`, live km/km² cap indicator, build options form, job status & install guide page.
- **Gate:** End-to-end user flow from drawing on mobile/desktop browser to downloading a playable zip.

### Milestone 3: Public Beta (Week 10–11)
- Auth (email magic link + Google OAuth), per-user daily limit (`2/day`, excluding permanent failures after 1 auto-retry).
- "Report a problem" modal (category + up to 4 screenshots to R2).
- 30-day auto-cleanup cron job in `api/`.
- Pre-build 5 curated Bangladesh maps: Dhaka–Chattogram Highway segment, Padma Bridge expressway, Hatirjheel, Marine Drive (Cox's Bazar), Dhaka Airport Road.
- **Gate:** Open beta launch with monitoring for 85%+ build success rate.

### Milestone 4: Polish & Localization (Week 12–14)
- Improved building roofs/facades, road markings, utility poles, guardrails, and tree density tuned to ESA WorldCover.
- Bangla (`বাংলা`) UI translation in `web/src/i18n/`.

### Milestone 5: Assetto Corsa Export (Phase 2, Week 15–20)
- Add `worker/src/drivbd_worker/ac_exporter.py` invoking headless Blender + KN5 exporter to generate `.kn5`, `surfaces.ini`, `models.ini`, `ui_track.json`, AI line placeholder, and preview.
- Unlock `game_target: "assetto_corsa"` in `web/` marked as experimental.

### Milestone 6: Bangladesh Flavor (Phase 3, Ongoing)
- Original/open-licensed traffic props (rickshaws, CNG auto-rickshaws, buses, trucks), dividers, footbridges, and toll plazas as optional BeamNG prop packs.

