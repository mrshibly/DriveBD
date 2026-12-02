import React, { useEffect, useMemo, useRef } from 'react';
import maplibregl from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import { Undo2, ArrowLeftRight, Trash2, Route, Pentagon } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import type { JobMode } from '../lib/api';
import {
  LIMITS,
  createCorridorPolygon,
  haversineDistanceKm,
  polygonAreaKm2,
  type Coord,
} from '../lib/geometry';

const DHAKA_CENTER: Coord = [90.4125, 23.8103];
const SOURCE_ID = 'drivbd-draw-source';

interface MapCanvasProps {
  t: TranslationDict;
  mode: JobMode;
  coords: Coord[];
  halfWidthM: number;
  flyTo: { center: Coord; zoom?: number; seq: number } | null;
  onModeChange: (mode: JobMode) => void;
  onCoordsChange: (coords: Coord[]) => void;
  onHalfWidthChange: (widthM: number) => void;
}

export const MapCanvas: React.FC<MapCanvasProps> = ({
  t,
  mode,
  coords,
  halfWidthM,
  flyTo,
  onModeChange,
  onCoordsChange,
  onHalfWidthChange,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const [mapError, setMapError] = React.useState<string | null>(null);
  const coordsRef = useRef<Coord[]>(coords);
  const onCoordsChangeRef = useRef(onCoordsChange);

  coordsRef.current = coords;
  onCoordsChangeRef.current = onCoordsChange;

  const metricValue = useMemo(() => {
    if (mode === 'road') return haversineDistanceKm(coords);
    return polygonAreaKm2(coords);
  }, [mode, coords]);

  const isWithinCap =
    mode === 'road'
      ? coords.length >= 2 && metricValue > 0 && metricValue <= LIMITS.MAX_ROAD_KM
      : coords.length >= 3 && metricValue > 0 && metricValue <= LIMITS.MAX_AREA_KM2;

  const isOverCap =
    mode === 'road' ? metricValue > LIMITS.MAX_ROAD_KM : metricValue > LIMITS.MAX_AREA_KM2;

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    let map: maplibregl.Map;
    try {
      map = new maplibregl.Map({
        container: containerRef.current,
        center: DHAKA_CENTER,
        zoom: 12,
        attributionControl: false,
        style: {
          version: 8,
          sources: {
            osm: {
              type: 'raster',
              tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
              tileSize: 256,
              attribution: 'OpenStreetMap contributors',
            },
          },
          layers: [
            {
              id: 'osm-tiles',
              type: 'raster',
              source: 'osm',
              minzoom: 0,
              maxzoom: 19,
            },
          ],
        },
      });
    } catch (err) {
      setMapError(err instanceof Error ? err.message : 'Map failed to initialize (WebGL required).');
      return;
    }

    map.addControl(new maplibregl.NavigationControl(), 'top-right');

    map.on('load', () => {
      map.addSource(SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      });

      map.addLayer({
        id: 'drivbd-fill',
        type: 'fill',
        source: SOURCE_ID,
        filter: ['==', ['geometry-type'], 'Polygon'],
        paint: {
          'fill-color': '#10b981',
          'fill-opacity': 0.25,
        },
      });

      map.addLayer({
        id: 'drivbd-line',
        type: 'line',
        source: SOURCE_ID,
        filter: ['in', ['geometry-type'], ['literal', ['LineString', 'Polygon']]],
        paint: {
          'line-color': '#059669',
          'line-width': 3,
        },
      });

      map.addLayer({
        id: 'drivbd-points',
        type: 'circle',
        source: SOURCE_ID,
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': 5,
          'circle-color': '#f59e0b',
          'circle-stroke-width': 2,
          'circle-stroke-color': '#111827',
        },
      });
    });

    map.on('click', (e) => {
      const nextPoint: Coord = [
        Number(e.lngLat.lng.toFixed(6)),
        Number(e.lngLat.lat.toFixed(6)),
      ];
      onCoordsChangeRef.current([...coordsRef.current, nextPoint]);
    });

    mapRef.current = map;

    return () => {
      map.remove();
      mapRef.current = null;
    };
  }, []);

  // Update GeoJSON source whenever geometry or mode/halfWidth changes
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;

    const updateSource = () => {
      const source = map.getSource(SOURCE_ID) as maplibregl.GeoJSONSource | undefined;
      if (!source) return;

      const features: GeoJSON.Feature[] = coords.map((pt) => ({
        type: 'Feature',
        properties: {},
        geometry: { type: 'Point', coordinates: pt },
      }));

      if (mode === 'road' && coords.length >= 2) {
        features.push({
          type: 'Feature',
          properties: {},
          geometry: { type: 'LineString', coordinates: coords },
        });
        const corridor = createCorridorPolygon(coords, halfWidthM);
        if (corridor.length >= 4) {
          features.push({
            type: 'Feature',
            properties: {},
            geometry: { type: 'Polygon', coordinates: [corridor] },
          });
        }
      } else if (mode === 'area' && coords.length >= 3) {
        const ring = [...coords, coords[0]];
        features.push({
          type: 'Feature',
          properties: {},
          geometry: { type: 'Polygon', coordinates: [ring] },
        });
      } else if (mode === 'area' && coords.length === 2) {
        features.push({
          type: 'Feature',
          properties: {},
          geometry: { type: 'LineString', coordinates: coords },
        });
      }

      source.setData({ type: 'FeatureCollection', features });
    };

    if (map.isStyleLoaded()) {
      updateSource();
    } else {
      map.once('load', updateSource);
    }
  }, [coords, mode, halfWidthM]);

  // Fly to searched or curated location
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !flyTo) return;
    map.flyTo({
      center: flyTo.center,
      zoom: flyTo.zoom ?? 14,
      essential: true,
    });
  }, [flyTo]);

  const handleUndo = () => {
    if (coords.length > 0) {
      onCoordsChange(coords.slice(0, -1));
    }
  };

  const handleReverse = () => {
    if (coords.length > 1) {
      onCoordsChange([...coords].reverse());
    }
  };

  const handleClear = () => {
    onCoordsChange([]);
  };

  return (
    <section className="card map-section" aria-label="Map editor">
      <div className="map-toolbar">
        <div className="mode-toggle" role="group" aria-label="Draw mode">
          <button
            type="button"
            className={`btn btn-sm ${mode === 'road' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => onModeChange('road')}
          >
            <Route size={15} />
            <span>{t.modeRoad}</span>
          </button>
          <button
            type="button"
            className={`btn btn-sm ${mode === 'area' ? 'btn-primary' : 'btn-secondary'}`}
            onClick={() => onModeChange('area')}
          >
            <Pentagon size={15} />
            <span>{t.modeArea}</span>
          </button>
        </div>

        {mode === 'road' && (
          <label className="width-slider">
            <span>
              {t.corridorHalfWidth}: <strong>{halfWidthM} m</strong>
            </span>
            <input
              type="range"
              min={LIMITS.MIN_WIDTH_M}
              max={LIMITS.MAX_WIDTH_M}
              step={25}
              value={halfWidthM}
              onChange={(e) => onHalfWidthChange(Number(e.target.value))}
            />
          </label>
        )}

        <div className="draw-actions">
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleUndo}
            disabled={coords.length === 0}
          >
            <Undo2 size={14} />
            <span>{t.undo}</span>
          </button>
          {mode === 'road' && (
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={handleReverse}
              disabled={coords.length < 2}
            >
              <ArrowLeftRight size={14} />
              <span>{t.reverse}</span>
            </button>
          )}
          <button
            type="button"
            className="btn btn-secondary btn-sm"
            onClick={handleClear}
            disabled={coords.length === 0}
          >
            <Trash2 size={14} />
            <span>{t.clear}</span>
          </button>
        </div>

        <div className="metric-pill">
          <span>
            {mode === 'road'
              ? `${metricValue.toFixed(2)} / ${LIMITS.MAX_ROAD_KM} km`
              : `${metricValue.toFixed(2)} / ${LIMITS.MAX_AREA_KM2} km²`}
          </span>
          <span
            className={`badge ${
              isOverCap ? 'badge-fail' : isWithinCap ? 'badge-pass' : 'badge-neutral'
            }`}
          >
            {isOverCap ? t.failBadge : t.passBadge}
          </span>
        </div>
      </div>

      <p className="map-hint">{mode === 'road' ? t.drawHintRoad : t.drawHintArea}</p>

      <div className="map-wrapper">
        <div ref={containerRef} className="map-canvas" />
        {mapError && (
          <div className="inline-error" style={{ padding: '1rem' }}>
            {mapError}
          </div>
        )}
        <div className="map-attribution">{t.osmAttribution}</div>
      </div>
    </section>
  );
};
