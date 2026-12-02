"""OpenStreetMap Overpass API fetcher with disk caching and local UTM projection."""

from dataclasses import dataclass
import json
from pathlib import Path
import httpx
from shapely.geometry import LineString, Point, Polygon

from drivbd_worker.geometry import ProjectedRegion, wgs84_to_local

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
OVERPASS_MIRRORS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
)
OVERPASS_HEADERS = {
    "User-Agent": "DrivBD/0.1 (+https://github.com/mrshibly/DriveBD)",
    "Accept": "application/json",
}


@dataclass
class OsmBundle:
    """OSM features projected into local meters centered on the build region."""

    roads: list[dict]
    buildings: list[dict]
    trees: list[tuple[float, float]]
    barriers: list[dict]
    water: list[dict]


def _build_overpass_query(bbox: tuple[float, float, float, float]) -> str:
    """Build an Overpass QL query for roads, buildings, barriers, water, and trees."""
    min_lon, min_lat, max_lon, max_lat = bbox
    b = f"{min_lat:.6f},{min_lon:.6f},{max_lat:.6f},{max_lon:.6f}"
    return (
        f"[out:json][timeout:60];("
        f'way["highway"]({b});'
        f'way["building"]({b});'
        f'way["barrier"]({b});'
        f'way["natural"="water"]({b});'
        f'node["natural"="tree"]({b});'
        f");(._;>;);out body;"
    )


def _load_or_fetch_overpass(
    bbox_wgs84: tuple[float, float, float, float],
    cache_dir: Path,
    client: httpx.Client | None,
) -> dict:
    """Return cached Overpass JSON if present, otherwise fetch and cache it."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache_file = cache_dir / "osm_cache.json"

    if cache_file.exists():
        return json.loads(cache_file.read_text(encoding="utf-8"))

    query = _build_overpass_query(bbox_wgs84)
    if client is not None:
        resp = client.post(OVERPASS_URL, data={"data": query}, headers=OVERPASS_HEADERS)
        resp.raise_for_status()
        raw = resp.json()
    else:
        last_exc: Exception | None = None
        raw = {}
        with httpx.Client(timeout=90.0, headers=OVERPASS_HEADERS, follow_redirects=True) as http:
            for endpoint in OVERPASS_MIRRORS:
                try:
                    resp = http.post(endpoint, data={"data": query})
                    resp.raise_for_status()
                    raw = resp.json()
                    last_exc = None
                    break
                except (httpx.HTTPError, ValueError) as exc:
                    last_exc = exc
        if last_exc is not None:
            raise last_exc

    cache_file.write_text(json.dumps(raw), encoding="utf-8")
    return raw


def _append_local_polygon(
    target: list[dict],
    way_id: int,
    coords: list[tuple[float, float]],
    tags: dict,
    region: ProjectedRegion,
) -> None:
    """Project a closed way to a local Polygon and append it if valid and non-empty."""
    if len(coords) < 4:
        return
    poly = wgs84_to_local(Polygon(coords), region.utm_epsg, region.origin_utm)
    if poly.is_valid and not poly.is_empty:
        target.append({"id": way_id, "geom": poly, "tags": tags})


def _append_local_line(
    target: list[dict],
    way_id: int,
    coords: list[tuple[float, float]],
    tags: dict,
    region: ProjectedRegion,
) -> None:
    """Project an open way to a local LineString and append it."""
    line = wgs84_to_local(LineString(coords), region.utm_epsg, region.origin_utm)
    target.append({"id": way_id, "geom": line, "tags": tags})


def fetch_osm_bundle(
    region: ProjectedRegion,
    cache_dir: Path,
    client: httpx.Client | None = None,
) -> OsmBundle:
    """Fetch OSM features for a projected region, caching the raw Overpass response on disk."""
    raw = _load_or_fetch_overpass(region.bbox_wgs84, cache_dir, client)

    nodes: dict[int, tuple[float, float]] = {}
    trees: list[tuple[float, float]] = []
    roads, buildings, barriers, water = [], [], [], []

    for el in raw.get("elements", []):
        if el["type"] == "node":
            nodes[el["id"]] = (el["lon"], el["lat"])
            if el.get("tags", {}).get("natural") == "tree":
                pt = wgs84_to_local(Point(el["lon"], el["lat"]), region.utm_epsg, region.origin_utm)
                trees.append((pt.x, pt.y))

    for el in raw.get("elements", []):
        if el["type"] != "way":
            continue
        tags = el.get("tags", {})
        coords = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
        if len(coords) < 2:
            continue

        if "highway" in tags:
            _append_local_line(roads, el["id"], coords, tags, region)
        elif "building" in tags and len(coords) >= 4:
            _append_local_polygon(buildings, el["id"], coords, tags, region)
        elif "barrier" in tags:
            _append_local_line(barriers, el["id"], coords, tags, region)
        elif tags.get("natural") == "water" and len(coords) >= 4:
            _append_local_polygon(water, el["id"], coords, tags, region)

    return OsmBundle(roads=roads, buildings=buildings, trees=trees, barriers=barriers, water=water)
