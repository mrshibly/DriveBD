"""Curated Bangladesh showcase maps endpoint."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/curated", tags=["curated"])

CURATED_MAPS: list[dict[str, Any]] = [
    {
        "id": "dhaka_chattogram_highway",
        "name": "Dhaka–Chattogram Highway",
        "map_name": "dhaka_ctg_hwy",
        "region": "Dhaka / Narayanganj",
        "mode": "road",
        "corridor_half_width_m": 300,
        "description": "High-speed N1 corridor across Kanchpur and Meghna Bridge.",
        "metadata": {
            "approx_length_km": 11.5,
            "highlights": ["N1 Highway", "Meghna Bridge", "River crossing"],
            "game_target": "beamng",
        },
        "bounds": {
            "type": "Polygon",
            "coordinates": [
                [
                    [90.515, 23.595],
                    [90.635, 23.595],
                    [90.635, 23.705],
                    [90.515, 23.705],
                    [90.515, 23.595],
                ]
            ],
        },
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [90.521, 23.701],
                [90.555, 23.668],
                [90.585, 23.642],
                [90.602, 23.627],
            ],
        },
    },
    {
        "id": "padma_bridge_expressway",
        "name": "Padma Bridge Expressway",
        "map_name": "padma_bridge_exp",
        "region": "Munshiganj / Shariatpur",
        "mode": "road",
        "corridor_half_width_m": 350,
        "description": "Iconic Padma Multipurpose Bridge and N8 expressway approaches.",
        "metadata": {
            "approx_length_km": 10.2,
            "highlights": ["Padma Bridge", "Toll Plaza", "N8 Expressway"],
            "game_target": "beamng",
        },
        "bounds": {
            "type": "Polygon",
            "coordinates": [
                [
                    [90.245, 23.385],
                    [90.295, 23.385],
                    [90.295, 23.485],
                    [90.245, 23.485],
                    [90.245, 23.385],
                ]
            ],
        },
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [90.262, 23.474],
                [90.265, 23.447],
                [90.269, 23.418],
                [90.273, 23.392],
            ],
        },
    },
    {
        "id": "hatirjheel",
        "name": "Hatirjheel",
        "map_name": "hatirjheel_dhaka",
        "region": "Dhaka",
        "mode": "area",
        "corridor_half_width_m": 300,
        "description": "Urban lakeside loop with sweeping overpasses and tight city junctions.",
        "metadata": {
            "approx_area_km2": 5.4,
            "highlights": ["Lakeside Loop", "Overpasses", "Central Dhaka"],
            "game_target": "beamng",
        },
        "bounds": {
            "type": "Polygon",
            "coordinates": [
                [
                    [90.394, 23.748],
                    [90.422, 23.748],
                    [90.422, 23.767],
                    [90.394, 23.767],
                    [90.394, 23.748],
                ]
            ],
        },
        "geometry": {
            "type": "Polygon",
            "coordinates": [
                [
                    [90.395, 23.749],
                    [90.421, 23.749],
                    [90.421, 23.766],
                    [90.395, 23.766],
                    [90.395, 23.749],
                ]
            ],
        },
    },
    {
        "id": "marine_drive_coxs_bazar",
        "name": "Marine Drive Cox's Bazar",
        "map_name": "marine_drive_cox",
        "region": "Cox's Bazar",
        "mode": "road",
        "corridor_half_width_m": 300,
        "description": "Scenic Bay of Bengal coastal drive from Kolatoli toward Himchari.",
        "metadata": {
            "approx_length_km": 12.0,
            "highlights": ["Coastal Highway", "Himchari Hills", "Bay of Bengal"],
            "game_target": "beamng",
        },
        "bounds": {
            "type": "Polygon",
            "coordinates": [
                [
                    [91.975, 21.325],
                    [92.035, 21.325],
                    [92.035, 21.430],
                    [91.975, 21.430],
                    [91.975, 21.325],
                ]
            ],
        },
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [91.984, 21.421],
                [91.999, 21.392],
                [92.015, 21.361],
                [92.027, 21.332],
            ],
        },
    },
    {
        "id": "dhaka_airport_road",
        "name": "Dhaka Airport Road",
        "map_name": "dhaka_airport_rd",
        "region": "Dhaka",
        "mode": "road",
        "corridor_half_width_m": 300,
        "description": "Multi-lane N3 arterial from Banani to Hazrat Shahjalal International Airport.",
        "metadata": {
            "approx_length_km": 8.6,
            "highlights": ["Banani Flyover", "Kurmitola", "Airport Terminal"],
            "game_target": "beamng",
        },
        "bounds": {
            "type": "Polygon",
            "coordinates": [
                [
                    [90.395, 23.792],
                    [90.415, 23.792],
                    [90.415, 23.860],
                    [90.395, 23.860],
                    [90.395, 23.792],
                ]
            ],
        },
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [90.402, 23.795],
                [90.404, 23.818],
                [90.408, 23.839],
                [90.409, 23.857],
            ],
        },
    },
]


@router.get("")
async def list_curated_maps() -> dict[str, Any]:
    return {"maps": CURATED_MAPS, "count": len(CURATED_MAPS)}
