import { describe, expect, it } from 'vitest';
import {
  LIMITS,
  createCorridorPolygon,
  haversineDistanceKm,
  polygonAreaKm2,
  validateMapName,
} from './geometry';

describe('LIMITS', () => {
  it('exposes expected v1 caps', () => {
    expect(LIMITS.MAX_ROAD_KM).toBe(15);
    expect(LIMITS.MAX_AREA_KM2).toBe(36);
    expect(LIMITS.MIN_WIDTH_M).toBe(100);
    expect(LIMITS.MAX_WIDTH_M).toBe(500);
    expect(LIMITS.DEFAULT_WIDTH_M).toBe(300);
  });
});

describe('haversineDistanceKm', () => {
  it('returns 0 for fewer than 2 points', () => {
    expect(haversineDistanceKm([])).toBe(0);
    expect(haversineDistanceKm([[90.4125, 23.8103]])).toBe(0);
  });

  it('computes ~111.19 km for 1 degree of latitude', () => {
    const dist = haversineDistanceKm([
      [90.0, 23.0],
      [90.0, 24.0],
    ]);
    expect(dist).toBeGreaterThan(110.5);
    expect(dist).toBeLessThan(112.0);
  });

  it('sums multi-segment polyline length', () => {
    const single = haversineDistanceKm([
      [90.4125, 23.8103],
      [90.4225, 23.8103],
    ]);
    const doubled = haversineDistanceKm([
      [90.4125, 23.8103],
      [90.4225, 23.8103],
      [90.4325, 23.8103],
    ]);
    expect(doubled).toBeCloseTo(single * 2, 3);
  });
});

describe('polygonAreaKm2', () => {
  it('returns 0 for fewer than 3 distinct points', () => {
    expect(polygonAreaKm2([])).toBe(0);
    expect(
      polygonAreaKm2([
        [90.4, 23.8],
        [90.41, 23.8],
      ]),
    ).toBe(0);
  });

  it('computes realistic area in km2 for a ~1km x ~1km box near Dhaka', () => {
    // At lat 23.81, 1 deg lat ~ 111.19 km -> 0.00899 deg ~ 1 km
    // 1 deg lon ~ 111.32 * cos(23.81 deg) ~ 101.8 km -> 0.00982 deg ~ 1 km
    const dLat = 1 / 111.195;
    const dLon = 1 / (111.32 * Math.cos((23.81 * Math.PI) / 180));
    const ring: [number, number][] = [
      [90.4, 23.81],
      [90.4 + dLon, 23.81],
      [90.4 + dLon, 23.81 + dLat],
      [90.4, 23.81 + dLat],
      [90.4, 23.81],
    ];
    const area = polygonAreaKm2(ring);
    expect(area).toBeGreaterThan(0.95);
    expect(area).toBeLessThan(1.05);
  });
});

describe('validateMapName', () => {
  it('accepts valid alphanumeric and underscore names of length 3-40', () => {
    expect(validateMapName('Dhaka_Highway_01')).toBe(true);
    expect(validateMapName('abc')).toBe(true);
    expect(validateMapName('A'.repeat(40))).toBe(true);
  });

  it('rejects too short, too long, spaces, or special characters', () => {
    expect(validateMapName('ab')).toBe(false);
    expect(validateMapName('A'.repeat(41))).toBe(false);
    expect(validateMapName('Dhaka Highway')).toBe(false);
    expect(validateMapName('Dhaka-Highway')).toBe(false);
    expect(validateMapName('ঢাকা')).toBe(false);
    expect(validateMapName('')).toBe(false);
  });
});

describe('createCorridorPolygon', () => {
  it('returns empty array for fewer than 2 points', () => {
    expect(createCorridorPolygon([[90.4125, 23.8103]], 300)).toEqual([]);
  });

  it('returns closed polygon ring around a 2-point road', () => {
    const poly = createCorridorPolygon(
      [
        [90.4125, 23.8103],
        [90.4225, 23.8103],
      ],
      300,
    );
    expect(poly.length).toBeGreaterThanOrEqual(5);
    expect(poly[0]).toEqual(poly[poly.length - 1]);
  });
});
