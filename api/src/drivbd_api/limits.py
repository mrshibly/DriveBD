"""Job validation, UTM geometry limits, and per-user daily quota enforcement."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from fastapi import HTTPException, status
from pydantic import BaseModel, Field, field_validator
from pyproj import Transformer
from shapely.geometry import shape
from shapely.ops import transform as shapely_transform

from drivbd_api.db import StoreProtocol

MAP_NAME_REGEX = re.compile(r"^[A-Za-z0-9_]{3,40}$")
MAX_ROAD_LENGTH_KM = 15.0
MAX_AREA_KM2 = 36.0
MIN_CORRIDOR_HALF_WIDTH_M = 100
MAX_CORRIDOR_HALF_WIDTH_M = 500
DEFAULT_CORRIDOR_HALF_WIDTH_M = 300
SUPPORTED_GAME_TARGETS = {"beamng"}


class BuildJobRequest(BaseModel):
    """Request payload for submitting a map build job."""

    map_name: str
    mode: Literal["road", "area"]
    corridor_half_width_m: int = Field(
        default=DEFAULT_CORRIDOR_HALF_WIDTH_M,
        ge=MIN_CORRIDOR_HALF_WIDTH_M,
        le=MAX_CORRIDOR_HALF_WIDTH_M,
    )
    geometry: dict[str, Any]
    options: dict[str, Any] = Field(default_factory=dict)
    terrain_source: str = "copernicus_glo30"
    game_target: str = "beamng"

    @field_validator("map_name")
    @classmethod
    def validate_map_name(cls, value: str) -> str:
        if not MAP_NAME_REGEX.match(value):
            raise ValueError(
                "map_name must be 3-40 characters of letters, digits, or underscores"
            )
        return value


def _utm_epsg_for_lon_lat(lon: float, lat: float) -> int:
    zone = int((lon + 180.0) // 6.0) + 1
    zone = max(1, min(60, zone))
    return (32600 if lat >= 0 else 32700) + zone


def project_to_utm(geometry_json: dict[str, Any]):
    """Parse GeoJSON geometry and project from WGS84 (EPSG:4326) to local UTM."""
    try:
        geom = shape(geometry_json)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid GeoJSON geometry: {exc}",
        ) from exc

    if geom.is_empty or not geom.is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Geometry must be non-empty and valid",
        )

    centroid = geom.centroid
    epsg = _utm_epsg_for_lon_lat(centroid.x, centroid.y)
    transformer = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
    return shapely_transform(transformer.transform, geom)


def validate_build_request(payload: BuildJobRequest) -> dict[str, float]:
    """Validate v1 game_target and UTM geometry size limits. Returns computed metrics."""
    if payload.game_target not in SUPPORTED_GAME_TARGETS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Unsupported game_target '{payload.game_target}'. "
                "Only 'beamng' is supported in v1."
            ),
        )

    geom_utm = project_to_utm(payload.geometry)

    if payload.mode == "road":
        if geom_utm.geom_type not in {"LineString", "MultiLineString"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Road mode requires a LineString or MultiLineString geometry",
            )
        length_km = geom_utm.length / 1000.0
        if length_km <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Road geometry must have positive length",
            )
        if length_km > MAX_ROAD_LENGTH_KM:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    f"Road length {length_km:.2f} km exceeds v1 limit of "
                    f"{MAX_ROAD_LENGTH_KM:.1f} km"
                ),
            )
        return {"length_km": round(length_km, 4)}

    # area mode
    if geom_utm.geom_type != "Polygon":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Area mode requires a Polygon geometry",
        )
    area_km2 = geom_utm.area / 1_000_000.0
    if area_km2 <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Area geometry must have positive area",
        )
    if area_km2 > MAX_AREA_KM2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Area {area_km2:.2f} km² exceeds v1 limit of "
                f"{MAX_AREA_KM2:.1f} km²"
            ),
        )
    return {"area_km2": round(area_km2, 4)}


def enforce_daily_quota(
    store: StoreProtocol,
    user_id: str,
    max_builds_per_day: int = 2,
    now: datetime | None = None,
) -> int:
    """Enforce daily non-failed build quota. Returns current count used today."""
    used_today = store.count_user_jobs_today(user_id, now=now)
    if used_today >= max_builds_per_day:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Daily build limit reached ({used_today}/{max_builds_per_day} "
                "non-failed builds used today UTC)."
            ),
        )
    return used_today
