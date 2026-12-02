# DrivBD — Free Bangladesh Map Builder for BeamNG.drive

Draw any real road or area in Bangladesh and receive a ready-to-drive map `.zip` for **BeamNG.drive** (v1), built from open geospatial data.

## Features (v1)
- **Interactive Map Drawing (`web/`):** MapLibre GL JS with Nominatim place search (Bangladesh-biased), Road polyline mode (`100–500 m` corridor half-width, max `15 km`), Area polygon mode (max `36 km²`), undo/reverse/clear, English & Bangla (`বাংলা`) UI, and 5 curated Bangladesh maps.
- **Automated Build Pipeline (`worker/`):** Fetches OpenStreetMap features (Overpass), Copernicus GLO-30 DEM heightmaps, and ESA WorldCover masks; smooths road elevations; extrudes procedural buildings, trees, guardrails, street lights, utility poles, and road markings; and packages a BeamNG.drive level `.zip` (`<= 500 MB`).
- **Backend API & Queue (`api/`):** FastAPI service with email magic-link & Google auth, `2/day` user quota (excluding permanent failures after 1 auto-retry), 30-day retention cleanup, Cloudflare R2 or local storage, Resend email notifications, and problem reporting with up to 4 screenshots.

## Quick Start (Docker Compose)

```bash
cp .env.example .env
docker compose up --build
```

- Web UI: `http://localhost:5173`
- API & Swagger docs: `http://localhost:8000/docs`

## Local Development

### 1. Worker CLI (`worker/`)
```powershell
cd worker
.\.venv\Scripts\pytest.exe tests -v
.\.venv\Scripts\drivbd-build.exe --job path\to\job.json --out .\build
```

### 2. Backend API (`api/`)
```powershell
cd api
.\.venv\Scripts\pytest.exe tests -v
.\.venv\Scripts\uvicorn.exe drivbd_api.main:create_app --factory --reload --port 8000
```

### 3. Web Frontend (`web/`)
```powershell
cd web
npm install
npx vitest run
npm run build
npm run dev
```

## Installing a Built Map in BeamNG.drive
1. Download `<map_name>.zip` from DrivBD.
2. Place the `.zip` file directly inside `%localappdata%\BeamNG.drive\<version>\mods\` (do not extract it).
3. Launch BeamNG.drive and select your map under **Freeroam**.

## Data Sources & Attribution
- **OpenStreetMap:** © OpenStreetMap contributors ([ODbL](https://opendatacommons.org/licenses/odbl/))
- **Terrain:** Copernicus GLO-30 Digital Elevation Model (Copernicus DEM)
- **Land Cover:** ESA WorldCover 10 m ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/))

