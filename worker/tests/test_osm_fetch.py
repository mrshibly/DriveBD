import json
from pathlib import Path
import httpx
import pytest
from drivbd_worker.config import BuildJobSpec
from drivbd_worker.geometry import prepare_region
from drivbd_worker.osm_fetch import fetch_osm_bundle


def _sample_region():
    spec = BuildJobSpec(
        map_name="dhaka_test",
        mode="road",
        geometry={"type": "LineString", "coordinates": [[90.400, 23.750], [90.405, 23.752]]},
    )
    return prepare_region(spec)


def test_fetch_osm_bundle_parses_roads_and_buildings(tmp_path: Path):
    region = _sample_region()

    mock_overpass = {
        "elements": [
            {"type": "node", "id": 1, "lat": 23.750, "lon": 90.400},
            {"type": "node", "id": 2, "lat": 23.752, "lon": 90.405},
            {"type": "node", "id": 3, "lat": 23.751, "lon": 90.401, "tags": {"natural": "tree"}},
            {
                "type": "way",
                "id": 10,
                "nodes": [1, 2],
                "tags": {"highway": "primary", "name": "Hatirjheel Link"},
            },
            {
                "type": "way",
                "id": 20,
                "nodes": [1, 2, 3, 1],
                "tags": {"building": "yes", "building:levels": "4"},
            },
        ]
    }

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=mock_overpass))
    with httpx.Client(transport=transport) as client:
        bundle = fetch_osm_bundle(region, cache_dir=tmp_path, client=client)

    assert len(bundle.roads) == 1
    assert bundle.roads[0]["tags"]["highway"] == "primary"
    assert len(bundle.buildings) == 1
    assert bundle.buildings[0]["tags"]["building:levels"] == "4"
    assert len(bundle.trees) == 1
    assert (tmp_path / "osm_cache.json").exists()


def test_fetch_osm_bundle_uses_disk_cache_without_network(tmp_path: Path):
    region = _sample_region()
    cached_payload = {
        "elements": [
            {"type": "node", "id": 1, "lat": 23.750, "lon": 90.400},
            {"type": "node", "id": 2, "lat": 23.752, "lon": 90.405},
            {"type": "way", "id": 11, "nodes": [1, 2], "tags": {"highway": "secondary"}},
        ]
    }
    (tmp_path / "osm_cache.json").write_text(json.dumps(cached_payload), encoding="utf-8")

    def fail_if_called(req):
        raise AssertionError("Network should not be called when osm_cache.json exists")

    transport = httpx.MockTransport(fail_if_called)
    with httpx.Client(transport=transport) as client:
        bundle = fetch_osm_bundle(region, cache_dir=tmp_path, client=client)

    assert len(bundle.roads) == 1
    assert bundle.roads[0]["id"] == 11
    assert bundle.roads[0]["tags"]["highway"] == "secondary"


def test_fetch_osm_bundle_parses_barriers_water_and_skips_incomplete_ways(tmp_path: Path):
    region = _sample_region()
    mock_overpass = {
        "elements": [
            {"type": "node", "id": 1, "lat": 23.750, "lon": 90.400},
            {"type": "node", "id": 2, "lat": 23.752, "lon": 90.405},
            {"type": "node", "id": 3, "lat": 23.751, "lon": 90.401},
            {"type": "node", "id": 4, "lat": 23.750, "lon": 90.404},
            # Barrier way
            {"type": "way", "id": 30, "nodes": [1, 2], "tags": {"barrier": "guard_rail"}},
            # Water polygon
            {"type": "way", "id": 40, "nodes": [1, 4, 2, 3, 1], "tags": {"natural": "water"}},
            # Incomplete building (< 4 coords) -> should be skipped
            {"type": "way", "id": 50, "nodes": [1, 2, 1], "tags": {"building": "yes"}},
            # Way referencing missing nodes -> < 2 coords -> should be skipped
            {"type": "way", "id": 60, "nodes": [998, 999], "tags": {"highway": "residential"}},
        ]
    }

    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=mock_overpass))
    with httpx.Client(transport=transport) as client:
        bundle = fetch_osm_bundle(region, cache_dir=tmp_path, client=client)

    assert len(bundle.barriers) == 1
    assert bundle.barriers[0]["tags"]["barrier"] == "guard_rail"
    assert len(bundle.water) == 1
    assert bundle.water[0]["geom"].is_valid
    assert len(bundle.buildings) == 0
    assert len(bundle.roads) == 0


def test_fetch_osm_bundle_raises_on_http_error(tmp_path: Path):
    region = _sample_region()
    transport = httpx.MockTransport(lambda req: httpx.Response(502, text="Bad Gateway"))
    with httpx.Client(transport=transport) as client:
        with pytest.raises(httpx.HTTPStatusError):
            fetch_osm_bundle(region, cache_dir=tmp_path, client=client)
    assert not (tmp_path / "osm_cache.json").exists()
