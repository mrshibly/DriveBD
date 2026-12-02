"""Tests for curated Bangladesh maps endpoint."""

from __future__ import annotations

from fastapi.testclient import TestClient

from drivbd_api.limits import BuildJobRequest, validate_build_request


def test_curated_maps_returns_five_bangladesh_maps(client: TestClient) -> None:
    resp = client.get("/curated")
    assert resp.status_code == 200
    data = resp.json()
    assert data["count"] == 5
    maps = data["maps"]
    assert len(maps) == 5

    names = {m["name"] for m in maps}
    assert names == {
        "Dhaka–Chattogram Highway",
        "Padma Bridge Expressway",
        "Hatirjheel",
        "Marine Drive Cox's Bazar",
        "Dhaka Airport Road",
    }

    for item in maps:
        assert "bounds" in item
        assert "geometry" in item
        assert "metadata" in item
        # Every curated map must satisfy v1 job validation limits
        req = BuildJobRequest(
            map_name=item["map_name"],
            mode=item["mode"],
            corridor_half_width_m=item["corridor_half_width_m"],
            geometry=item["geometry"],
            game_target="beamng",
        )
        validate_build_request(req)
