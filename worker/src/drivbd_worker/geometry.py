"""Geometry validation, PRD size-cap enforcement, and Bangladesh UTM projection."""

from dataclasses import dataclass
from pyproj import Transformer
import shapely
from shapely.geometry import LineString, Polygon, shape

from drivbd_worker.config import BuildJobSpec, LIMITS


class GeometryLimitError(ValueError):
    """Raised when input geometry is invalid or exceeds PRD size caps."""


@dataclass(frozen=True)
class ProjectedRegion:
    """Validated build region projected into local meters centered on its UTM centroid."""

    utm_epsg: int
    origin_utm: tuple[float, float]
    bbox_wgs84: tuple[float, float, float, float]  # (min_lon, min_lat, max_lon, max_lat)
    region_utm: Polygon
    centerline_utm: LineString | None
    length_km: float | None
    area_km2: float


def choose_bd_utm_epsg(lon: float) -> int:
    """Select WGS 84 / UTM zone 45N (< 90E) or 46N (>= 90E) for Bangladesh."""
    return 32645 if lon < 90.0 else 32646


def _shift_to_origin(geom, origin_utm: tuple[float, float]):
    """Translate UTM coordinates so origin_utm becomes (0, 0), preserving Z if present."""
    ox, oy = origin_utm
    return shapely.transform(
        geom,
        lambda x, y, z=None: (x - ox, y - oy) if z is None else (x - ox, y - oy, z),
        include_z=None,
        interleaved=False,
    )


def wgs84_to_local(geom, utm_epsg: int, origin_utm: tuple[float, float]):
    """Project a WGS84 Shapely geometry into local meters centered at origin_utm."""
    transformer = Transformer.from_crs("EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True)
    ox, oy = origin_utm

    def _fn(x, y, z=None):
        tx, ty = transformer.transform(x, y)
        return (tx - ox, ty - oy) if z is None else (tx - ox, ty - oy, z)

    return shapely.transform(geom, _fn, include_z=None, interleaved=False)


def prepare_region(spec: BuildJobSpec) -> ProjectedRegion:
    """Validate input geometry, enforce PRD size caps, and project to local UTM meters."""
    geom_wgs84 = shape(spec.geometry)
    if not geom_wgs84.is_valid or geom_wgs84.is_empty:
        raise GeometryLimitError("Input geometry is empty or invalid.")

    centroid = geom_wgs84.centroid
    utm_epsg = choose_bd_utm_epsg(centroid.x)

    to_utm = Transformer.from_crs("EPSG:4326", f"EPSG:{utm_epsg}", always_xy=True).transform
    to_wgs = Transformer.from_crs(f"EPSG:{utm_epsg}", "EPSG:4326", always_xy=True).transform
    geom_utm = shapely.transform(geom_wgs84, to_utm, include_z=None, interleaved=False)

    if spec.mode == "road":
        if not isinstance(geom_utm, LineString):
            raise GeometryLimitError("Road mode requires a LineString geometry.")
        length_km = geom_utm.length / 1000.0
        if length_km > LIMITS.max_road_length_km:
            raise GeometryLimitError(
                f"Road length {length_km:.2f} km exceeds limit of {LIMITS.max_road_length_km} km."
            )
        corridor_utm = geom_utm.buffer(spec.corridor_half_width_m, cap_style="round")
        center_utm = corridor_utm.centroid
        origin_utm = (center_utm.x, center_utm.y)
        local_region = _shift_to_origin(corridor_utm, origin_utm)
        local_line = _shift_to_origin(geom_utm, origin_utm)
        corridor_wgs = shapely.transform(corridor_utm, to_wgs, include_z=None, interleaved=False)
        return ProjectedRegion(
            utm_epsg=utm_epsg,
            origin_utm=origin_utm,
            bbox_wgs84=corridor_wgs.bounds,
            region_utm=local_region,
            centerline_utm=local_line,
            length_km=length_km,
            area_km2=local_region.area / 1_000_000.0,
        )

    if not isinstance(geom_utm, Polygon):
        raise GeometryLimitError("Area mode requires a Polygon geometry.")
    area_km2 = geom_utm.area / 1_000_000.0
    if area_km2 > LIMITS.max_area_km2:
        raise GeometryLimitError(
            f"Area {area_km2:.2f} km² exceeds limit of {LIMITS.max_area_km2} km²."
        )
    center_utm = geom_utm.centroid
    origin_utm = (center_utm.x, center_utm.y)
    local_region = _shift_to_origin(geom_utm, origin_utm)
    return ProjectedRegion(
        utm_epsg=utm_epsg,
        origin_utm=origin_utm,
        bbox_wgs84=geom_wgs84.bounds,
        region_utm=local_region,
        centerline_utm=None,
        length_km=None,
        area_km2=area_km2,
    )
