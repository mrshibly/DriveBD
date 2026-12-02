"""Configuration limits, road defaults, and job specification schema."""

from dataclasses import dataclass
from typing import Any, Literal
from pydantic import BaseModel, Field


@dataclass(frozen=True)
class Limits:
    """Hard operational limits for build jobs."""

    max_road_length_km: float = 15.0
    max_area_km2: float = 36.0
    min_corridor_half_width_m: int = 100
    max_corridor_half_width_m: int = 500
    default_corridor_half_width_m: int = 300
    max_zip_bytes: int = 500 * 1024 * 1024


LIMITS = Limits()

# Bangladesh highway defaults when OSM tags are missing (widths in meters, speed in km/h)
BD_ROAD_DEFAULTS: dict[str, dict[str, float | int | str]] = {
    "motorway": {"lanes": 4, "width_m": 16.0, "speed_kph": 80, "surface": "asphalt"},
    "trunk": {"lanes": 4, "width_m": 14.0, "speed_kph": 70, "surface": "asphalt"},
    "primary": {"lanes": 2, "width_m": 9.0, "speed_kph": 60, "surface": "asphalt"},
    "secondary": {"lanes": 2, "width_m": 7.5, "speed_kph": 50, "surface": "asphalt"},
    "tertiary": {"lanes": 2, "width_m": 6.5, "speed_kph": 40, "surface": "asphalt"},
    "residential": {"lanes": 1, "width_m": 4.5, "speed_kph": 25, "surface": "asphalt"},
    "unclassified": {"lanes": 1, "width_m": 4.0, "speed_kph": 25, "surface": "paved"},
}


class BuildOptions(BaseModel):
    """Toggleable map generation layers."""

    buildings: bool = True
    trees: bool = True
    guardrails: bool = True
    street_lights: bool = True
    utility_poles: bool = True
    road_markings: bool = True


class BuildJobSpec(BaseModel):
    """Validated input specification for a BeamNG map build job."""

    map_name: str = Field(pattern=r"^[A-Za-z0-9_]{3,40}$")
    mode: Literal["road", "area"]
    corridor_half_width_m: int = Field(
        default=LIMITS.default_corridor_half_width_m,
        ge=LIMITS.min_corridor_half_width_m,
        le=LIMITS.max_corridor_half_width_m,
    )
    geometry: dict[str, Any]
    options: BuildOptions = Field(default_factory=BuildOptions)
    terrain_source: Literal["copernicus_glo30"] = "copernicus_glo30"
    game_target: Literal["beamng"] = "beamng"
