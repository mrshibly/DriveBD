export type Coord = [number, number]; // [lon, lat]

export const LIMITS = {
  MAX_ROAD_KM: 15,
  MAX_AREA_KM2: 36,
  MIN_WIDTH_M: 100,
  MAX_WIDTH_M: 500,
  DEFAULT_WIDTH_M: 300,
  MAX_REPORT_SCREENSHOTS: 4,
} as const;

const EARTH_RADIUS_KM = 6371.0088;
const EARTH_RADIUS_M = 6378137;
const MAP_NAME_REGEX = /^[A-Za-z0-9_]{3,40}$/;

function toRad(deg: number): number {
  return (deg * Math.PI) / 180;
}

/** Compute total geodesic length in km for a [lon, lat] LineString. */
export function haversineDistanceKm(coords: Coord[]): number {
  if (coords.length < 2) return 0;
  let total = 0;
  for (let i = 1; i < coords.length; i++) {
    const [lon1, lat1] = coords[i - 1];
    const [lon2, lat2] = coords[i];
    const dLat = toRad(lat2 - lat1);
    const dLon = toRad(lon2 - lon1);
    const a =
      Math.sin(dLat / 2) ** 2 +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLon / 2) ** 2;
    total += 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)));
  }
  return total;
}

/**
 * Compute geodesic polygon area in km^2 using the spherical excess formula
 * (Chamberlain & Duquette) for a [lon, lat] ring.
 */
export function polygonAreaKm2(ring: Coord[]): number {
  if (ring.length < 3) return 0;
  const closed =
    ring[0][0] === ring[ring.length - 1][0] && ring[0][1] === ring[ring.length - 1][1]
      ? ring
      : [...ring, ring[0]];
  if (closed.length < 4) return 0;

  let areaRad = 0;
  for (let i = 0; i < closed.length - 1; i++) {
    const [lon1, lat1] = closed[i];
    const [lon2, lat2] = closed[i + 1];
    areaRad += toRad(lon2 - lon1) * (2 + Math.sin(toRad(lat1)) + Math.sin(toRad(lat2)));
  }
  const areaM2 = Math.abs((areaRad * EARTH_RADIUS_M * EARTH_RADIUS_M) / 2);
  return areaM2 / 1_000_000;
}

/** Validate map name against ^[A-Za-z0-9_]{3,40}$. */
export function validateMapName(name: string): boolean {
  return MAP_NAME_REGEX.test(name);
}

/**
 * Build an approximate closed corridor polygon around a road LineString
 * for live preview on the map.
 */
export function createCorridorPolygon(coords: Coord[], halfWidthM: number): Coord[] {
  if (coords.length < 2) return [];
  const leftSide: Coord[] = [];
  const rightSide: Coord[] = [];

  for (let i = 0; i < coords.length; i++) {
    const [lon, lat] = coords[i];
    const prev = coords[Math.max(0, i - 1)];
    const next = coords[Math.min(coords.length - 1, i + 1)];

    const cosLat = Math.max(0.1, Math.cos(toRad(lat)));
    const dx = (next[0] - prev[0]) * cosLat;
    const dy = next[1] - prev[1];
    const len = Math.hypot(dx, dy) || 1;

    // Perpendicular unit vector in local meter-scaled space
    const nx = -dy / len;
    const ny = dx / len;

    const metersPerDegLat = 111_320;
    const metersPerDegLon = 111_320 * cosLat;

    const dLon = (nx * halfWidthM) / metersPerDegLon;
    const dLat = (ny * halfWidthM) / metersPerDegLat;

    leftSide.push([lon + dLon, lat + dLat]);
    rightSide.push([lon - dLon, lat - dLat]);
  }

  const ring = [...leftSide, ...rightSide.reverse()];
  ring.push(ring[0]);
  return ring;
}
