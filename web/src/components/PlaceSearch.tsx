import React, { useEffect, useState } from 'react';
import { Search, MapPin } from 'lucide-react';
import type { TranslationDict } from '../i18n/strings';
import type { Coord } from '../lib/geometry';

interface NominatimResult {
  place_id: number;
  display_name: string;
  lat: string;
  lon: string;
}

interface PlaceSearchProps {
  t: TranslationDict;
  onSelectLocation: (center: Coord, label: string) => void;
}

export const PlaceSearch: React.FC<PlaceSearchProps> = ({ t, onSelectLocation }) => {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<NominatimResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const trimmed = query.trim();
    if (trimmed.length < 2) {
      setResults([]);
      setOpen(false);
      return;
    }

    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLoading(true);
      try {
        const url = `https://nominatim.openstreetmap.org/search?format=json&countrycodes=bd&limit=6&q=${encodeURIComponent(
          trimmed,
        )}`;
        const res = await fetch(url, {
          signal: controller.signal,
          headers: { Accept: 'application/json' },
        });
        if (!res.ok) throw new Error('Geocoder error');
        const data = (await res.json()) as NominatimResult[];
        setResults(data);
        setOpen(true);
      } catch (err) {
        if ((err as Error).name !== 'AbortError') {
          setResults([]);
        }
      } finally {
        setLoading(false);
      }
    }, 350);

    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [query]);

  const handleSelect = (item: NominatimResult) => {
    const lon = Number.parseFloat(item.lon);
    const lat = Number.parseFloat(item.lat);
    if (Number.isFinite(lon) && Number.isFinite(lat)) {
      onSelectLocation([lon, lat], item.display_name);
    }
    setOpen(false);
  };

  return (
    <div className="place-search">
      <div className="search-input-wrap">
        <Search size={16} className="search-icon" />
        <input
          type="search"
          className="input search-input"
          placeholder={t.searchPlaceholder}
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onFocus={() => results.length > 0 && setOpen(true)}
          aria-label={t.searchPlaceholder}
        />
      </div>

      {loading && <div className="search-dropdown search-status">{t.searching}</div>}

      {open && !loading && (
        <ul className="search-dropdown" role="listbox">
          {results.length === 0 ? (
            <li className="search-empty">{t.noResults}</li>
          ) : (
            results.map((item) => (
              <li key={item.place_id}>
                <button
                  type="button"
                  className="search-result-btn"
                  onClick={() => handleSelect(item)}
                >
                  <MapPin size={14} />
                  <span>{item.display_name}</span>
                </button>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
};
