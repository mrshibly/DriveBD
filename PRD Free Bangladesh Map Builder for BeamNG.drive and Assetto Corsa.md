# PRD: Free Bangladesh Map Builder for BeamNG.drive and Assetto Corsa

Working title: **DrivBD** (rename freely) Version: 0.1 (draft) Owner: You (solo builder) Status: Ready to build

## 1. Summary

DrivBD is a free web tool where a user draws a real road or area in Bangladesh and receives a ready-to-drive map for BeamNG.drive (phase 1) and Assetto Corsa (phase 2). The map is generated from free open data (OpenStreetMap, Copernicus DEM, ESA WorldCover). The project is inspired by paid services like DrivEarth, but is free, open, and focused on Bangladesh.

## 2. Problem and Opportunity

- Drivers and modders in Bangladesh and the diaspora want to drive familiar roads (Dhaka, Chattogram, Dhaka-Mymensingh Highway, Padma Bridge expressway) in realistic sim games.
- Existing map builders are paid, global, and do not reflect Bangladesh specifics (dense roadside buildings, low-lying terrain, local vehicles and traffic).
- Building a map by hand in Blender takes many hours and requires technical skill.
- Open data for Bangladesh is good enough in cities and along main highways to produce a convincing result.

## 3. Goals and Non-Goals

### Goals

1. A user with no modding skill can get a playable BeamNG map in under 10 minutes of effort (excluding build wait time).
2. Completely free to use, with no payment flow.
3. Output works in game with no manual fixing for at least 80% of builds.
4. Source code is open so the community can contribute.

### Non-Goals (v1)

- No paid plans or payments.
- No 1 m LiDAR terrain (not available for Bangladesh).
- No custom-textured detailed houses (v1 uses simple generated buildings).
- No multiplayer or hosting of game servers.
- No support for games other than BeamNG.drive and (later) Assetto Corsa.
- No areas larger than the size cap (see section 7).

## 4. Target Users

| Persona | Description | Need |
| --- | --- | --- |
| Local sim driver | Plays BeamNG or Assetto Corsa, lives in Bangladesh | Drive home roads, cruise, drift, test cars |
| Diaspora driver | Misses home | Revisit familiar streets in game |
| Modder / content creator | Makes videos or mods | Fast base map to build on |
| Hobbyist developer | Wants to extend the tool | Clean open-source codebase |

## 5. User Stories

1. As a driver, I can search for a place (e.g. "Hatirjheel, Dhaka") and jump to it on the map.
2. As a driver, I can draw a road line or an area polygon on the map.
3. As a driver, I can see the estimated size and whether it is within the limit before building.
4. As a driver, I can name my map and choose options (buildings, trees, traffic props).
5. As a driver, I can see build progress and get notified when it is ready.
6. As a driver, I can download a zip and follow a short install guide.
7. As a driver, I can re-download or delete my previous maps.
8. As a modder, I can report a map problem with a screenshot.

## 6. Functional Requirements

### 6.1 Map Drawing (Frontend)

- Interactive map using MapLibre GL JS or Leaflet with OSM-based tiles.
- Place search (Nominatim geocoding), with Bangladesh bias.
- Two modes: **Road** (polyline with adjustable width each side, default 300 m, range 100 to 500 m) and **Area** (polygon).
- Undo, reverse, and clear controls.
- Live display of length (km) or area (km2) and a pass/fail against the size cap.
- Attribution to OpenStreetMap contributors shown on the map.

### 6.2 Build Options

- Map name (letters, numbers, underscore; locked after build).
- Toggles (all default on unless noted): buildings, trees, guardrails, street lights, utility poles, road markings.
- Terrain source: Copernicus GLO-30 (default).
- Game target: BeamNG.drive (v1). Assetto Corsa appears greyed out as "coming soon" until phase 2.

### 6.3 Accounts (minimal)

- Sign in with email magic link or Google. Needed only to keep a map history and prevent abuse.
- Rate limit per account (see section 7).

### 6.4 Build Pipeline (Backend)

Steps run as an async job:

1. **Fetch OSM data** for the bounding box via Overpass API (roads, buildings, landuse, barriers, power lines, street lamps, trees, water).
2. **Fetch terrain** from Copernicus GLO-30 tiles, crop to the bounding box, resample, and generate a heightmap.
3. **Fetch land cover** from ESA WorldCover for ground textures and tree placement.
4. **Process roads**: build a road graph, assign lane count, width, surface, and speed from OSM tags, with Bangladesh defaults where tags are missing. Snap roads to the terrain. Smooth sharp elevation spikes.
5. **Generate meshes**: buildings (extruded footprints using height or levels tags, default 2 to 4 floors in urban areas), simple roofs, trees, poles, guardrails.
6. **Export to BeamNG**: create a level folder (heightmap, terrain materials, road network, decal roads, static meshes, spawn point, info.json, preview image).
7. **Package** into a zip and store it.
8. **Notify** the user (email and in-app).

### 6.5 Delivery

- Download page with zip, file size, build log summary, and install steps.
- Maps kept for 30 days, then auto-deleted (to control storage cost). Users can re-build.

### 6.6 Feedback

- "Report a problem" form with category (roads, terrain, buildings, won't load, other), description, and up to 4 screenshots.

### 6.7 Phase 2: Assetto Corsa Export

- Generate KN5 meshes, surfaces.ini, models.ini, ui\_track.json, AI line placeholder, and preview. Likely implemented through a Blender headless script and a KN5 exporter.
- Mark as experimental until AI lines and pit boxes are handled.

### 6.8 Phase 3: Bangladesh Flavor (differentiator)

- Traffic props: parked rickshaws, CNG auto-rickshaws, buses, trucks (as BeamNG-compatible mod pack or placeholders).
- Local signage and road-furniture variations (dividers, footbridges, toll plazas).
- Curated one-click maps: Dhaka-Chattogram Highway, Padma Bridge expressway, Hatirjheel, Marine Drive (Cox's Bazar), Dhaka airport road.

## 7. Constraints, Limits, and Cost Control

Because the service is free, limits keep it sustainable:

| Limit | v1 value |
| --- | --- |
| Max road length | 15 km |
| Max area | 6 km x 6 km (36 km2) |
| Builds per user per day | 2 |
| Concurrent builds (global) | 2 (queue the rest) |
| Map retention | 30 days |
| Max zip size | 500 MB |

Hosting options for the build worker, cheapest first: your own PC running the worker, a single low-cost VPS, or a cloud function plus queue. Start with one worker and a job queue.

## 8. Data Sources and Licensing

| Data | Source | License / Requirement |
| --- | --- | --- |
| Roads, buildings, features | OpenStreetMap (Overpass API) | ODbL: credit "OpenStreetMap contributors", share-alike on derived databases |
| Terrain | Copernicus GLO-30 DEM | Free, with attribution per Copernicus terms |
| Land cover | ESA WorldCover | CC BY 4.0 |
| Geocoding | Nominatim | Follow usage policy; cache and rate-limit, or self-host later |
| Basemap tiles | OSM-compatible tile provider | Follow tile usage policy; use a provider that allows your traffic |

Note: do not hit public Overpass or Nominatim servers heavily. Cache responses and consider a regional OSM extract of Bangladesh (Geofabrik) loaded into a local database for reliability.

## 9. Suggested Tech Stack

- **Frontend:** React or plain TypeScript, MapLibre GL JS, hosted on Cloudflare Pages or Vercel (free tier).
- **Backend API:** Node (Fastify) or Python (FastAPI).
- **Job queue:** Redis with BullMQ or Celery, or a simple Postgres-backed queue to start.
- **Build worker:** Python, using libraries such as osmium or osmnx (OSM), rasterio (DEM), shapely (geometry), numpy, trimesh (meshes). Blender in headless mode for phase 2.
- **Storage:** Cloudflare R2 or Backblaze B2 (cheap object storage with free egress options).
- **Database:** Postgres (Supabase or Neon free tier) for users, jobs, and reports.
- **Auth:** Supabase Auth or magic-link email.
- **Email:** Resend or similar free tier.

## 10. Non-Functional Requirements

- **Performance:** map drawing UI loads in under 3 seconds on a mid-range phone on 4G. Typical 5 km road builds finish in under 20 minutes.
- **Reliability:** failed builds retry once automatically, then show a clear error and do not count against the daily limit.
- **Mobile-first drawing:** users in Bangladesh often browse on phones, so drawing and ordering must work well on mobile. Downloads happen on PC.
- **Language:** English first, Bangla (বাংলা) UI as a high-priority follow-up.
- **Privacy:** store only email and map history. Provide delete-my-account and delete-my-maps.
- **Accessibility:** keyboard navigation for forms and sufficient color contrast.

## 11. Success Metrics

| Metric | Target (first 3 months) |
| --- | --- |
| Maps successfully built | 500 |
| Build success rate | 85% or higher |
| Median build time (5 km road) | Under 20 minutes |
| Download rate (built maps downloaded) | 70% or higher |
| Problem report rate | Under 15% of builds |
| Community contributors (PRs or issues) | 10 |

## 12. Milestones

| Milestone | Scope | Estimated effort |
| --- | --- | --- |
| M0: Proof of concept | Manually generate one Dhaka road as a BeamNG level using scripts (no UI) | 1 to 2 weeks |
| M1: Core pipeline | Automated build from a GeoJSON line: OSM, DEM, roads, buildings, export, zip | 3 to 4 weeks |
| M2: Web app MVP | Drawing UI, search, naming, job queue, download page, email notification | 3 weeks |
| M3: Public beta | Accounts, rate limits, reports, install guide, 5 curated Bangladesh maps | 2 weeks |
| M4: Polish | Trees, poles, guardrails, better buildings, Bangla UI | 3 weeks |
| M5: Assetto Corsa | KN5 export, experimental release | 4 to 6 weeks |
| M6: Bangladesh flavor | Local traffic props, curated landmarks | Ongoing |

## 13. Risks and Mitigations

| Risk | Impact | Mitigation |
| --- | --- | --- |
| OSM data is sparse or inaccurate in rural areas | Empty or odd maps | Show a data-quality hint before build; apply sensible defaults; encourage OSM edits |
| Low-lying flat terrain from 30 m DEM looks bland or has noise | Poor realism | Smooth DEM, add subtle noise, ensure roads follow bridges and embankments (use OSM bridge and layer tags) |
| BeamNG level format changes between game versions | Maps break | Pin tested game version, document it, add automated export tests |
| Compute and storage cost grows | Project becomes unaffordable | Strict limits, 30-day retention, donations or sponsors link, local worker |
| Public API overuse (Overpass, Nominatim) | Blocked or throttled | Cache, use Geofabrik extract and local database |
| Assetto Corsa export complexity | Delays | Ship BeamNG first; treat AC as experimental |
| Legal: copyrighted game assets or brand content | Takedowns | Use only original or open-licensed assets; keep tool separate from game files |
| Abuse (spam builds) | Cost spike | Auth, rate limits, queue caps |

## 14. Open Questions

1. Will the build worker run on your own machine or a rented server?
2. Will you accept donations or sponsors to cover hosting?
3. Should curated Bangladesh maps be pre-built and downloadable without an account?
4. Which BeamNG version will be the supported baseline?
5. Open-source license for the code (MIT, GPL, other)?

## 15. First Steps This Week

1. Install BeamNG.drive (or confirm your version) and Blender with Blosm to inspect how an OSM import looks.
2. Download the Bangladesh OSM extract from Geofabrik and a Copernicus DEM tile covering Dhaka.
3. Pick one 3 km Dhaka road and produce a heightmap plus a road centerline as GeoJSON.
4. Study the BeamNG level folder structure and hand-assemble a minimal level with your heightmap and one road.
5. Turn those manual steps into a script. That script is the seed of your build pipeline (M0).
