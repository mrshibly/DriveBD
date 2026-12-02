import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Globe, Moon, Sun } from 'lucide-react';
import { AuthBar } from './components/AuthBar';
import { BuildOptions } from './components/BuildOptions';
import { CURATED_MAPS, CuratedMaps } from './components/CuratedMaps';
import { JobStatusList } from './components/JobStatusList';
import { MapCanvas } from './components/MapCanvas';
import { PlaceSearch } from './components/PlaceSearch';
import { ReportModal } from './components/ReportModal';
import { STRINGS, type Lang } from './i18n/strings';
import {
  createJob,
  deleteJob,
  downloadJobZip,
  getMe,
  getStoredToken,
  listCurated,
  listJobs,
  type BuildOptionsPayload,
  type CuratedMapItem,
  type Job,
  type JobMode,
  type User,
} from './lib/api';
import {
  LIMITS,
  haversineDistanceKm,
  polygonAreaKm2,
  validateMapName,
  type Coord,
} from './lib/geometry';

const DEFAULT_OPTIONS: BuildOptionsPayload = {
  buildings: true,
  trees: true,
  guardrails: true,
  street_lights: true,
  utility_poles: true,
  road_markings: true,
};

export const App: React.FC = () => {
  const [lang, setLang] = useState<Lang>('en');
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');
  const [user, setUser] = useState<User | null>(null);

  const [mode, setMode] = useState<JobMode>('road');
  const [coords, setCoords] = useState<Coord[]>([]);
  const [halfWidthM, setHalfWidthM] = useState<number>(LIMITS.DEFAULT_WIDTH_M);
  const [flyTo, setFlyTo] = useState<{ center: Coord; zoom?: number; seq: number } | null>(null);

  const [mapName, setMapName] = useState('Dhaka_Custom_01');
  const [options, setOptions] = useState<BuildOptionsPayload>(DEFAULT_OPTIONS);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);

  const [curated, setCurated] = useState<CuratedMapItem[]>(CURATED_MAPS);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [jobsLoading, setJobsLoading] = useState(false);

  const [reportJobId, setReportJobId] = useState<string | null>(null);
  const [reportOpen, setReportOpen] = useState(false);

  const t = STRINGS[lang];

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  const refreshJobs = useCallback(async () => {
    if (!getStoredToken()) {
      setJobs([]);
      return;
    }
    setJobsLoading(true);
    try {
      const data = await listJobs();
      setJobs(data);
    } catch {
      // Ignore transient errors when backend is offline
    } finally {
      setJobsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (getStoredToken()) {
      getMe()
        .then((u) => {
          setUser(u);
          return refreshJobs();
        })
        .catch(() => {
          setUser(null);
        });
    }

    listCurated()
      .then((items) => {
        if (Array.isArray(items) && items.length > 0) {
          setCurated(items);
        }
      })
      .catch(() => {
        // Fallback to built-in CURATED_MAPS
      });
  }, [refreshJobs]);

  useEffect(() => {
    const hasActive = jobs.some((j) =>
      j.status === 'queued' || j.status === 'running' || j.status === 'retrying',
    );
    if (!hasActive || !user) return;

    const timer = window.setInterval(() => {
      refreshJobs();
    }, 6000);
    return () => window.clearInterval(timer);
  }, [jobs, user, refreshJobs]);

  const geometryValid = useMemo(() => {
    if (mode === 'road') {
      const km = haversineDistanceKm(coords);
      return coords.length >= 2 && km > 0 && km <= LIMITS.MAX_ROAD_KM;
    }
    const km2 = polygonAreaKm2(coords);
    return coords.length >= 3 && km2 > 0 && km2 <= LIMITS.MAX_AREA_KM2;
  }, [mode, coords]);

  const canSubmit = Boolean(user && geometryValid && validateMapName(mapName));

  const handleModeChange = (nextMode: JobMode) => {
    if (nextMode !== mode) {
      setMode(nextMode);
      setCoords([]);
    }
  };

  const handleSelectLocation = (center: Coord) => {
    setFlyTo((prev) => ({ center, zoom: 14, seq: (prev?.seq ?? 0) + 1 }));
  };

  const handleSelectPreset = (item: CuratedMapItem) => {
    setMode(item.mode);
    setHalfWidthM(item.corridor_half_width_m);
    setCoords(item.coordinates);
    setMapName(item.map_name);
    if (item.coordinates.length > 0) {
      setFlyTo((prev) => ({
        center: item.coordinates[0],
        zoom: 13,
        seq: (prev?.seq ?? 0) + 1,
      }));
    }
  };

  const handleSubmitBuild = async () => {
    if (!canSubmit) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const geometry_json =
        mode === 'road'
          ? { type: 'LineString' as const, coordinates: coords }
          : { type: 'Polygon' as const, coordinates: [[...coords, coords[0]]] };

      const job = await createJob({
        map_name: mapName,
        mode,
        corridor_half_width_m: halfWidthM,
        geometry_json,
        options_json: options,
        terrain_source: 'copernicus_glo30',
        game_target: 'beamng',
      });
      setJobs((prev) => [job, ...prev]);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : 'Failed to submit build');
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteJob = async (jobId: string) => {
    try {
      await deleteJob(jobId);
      setJobs((prev) => prev.filter((j) => j.id !== jobId));
    } catch {
      // Ignore
    }
  };

  const handleDownloadJob = async (job: Job) => {
    try {
      await downloadJobZip(job.id, job.map_name);
    } catch {
      // Ignore
    }
  };

  return (
    <div className="app-shell">
      <header className="top-bar">
        <div className="top-bar-inner">
          <div className="brand">
            <h1 className="brand-title">{t.appName}</h1>
            <span className="brand-tagline">{t.appTagline}</span>
          </div>

          <div className="top-controls">
            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setLang((prev) => (prev === 'en' ? 'bn' : 'en'))}
              aria-label="Toggle language"
            >
              <Globe size={15} />
              <span>{t.langToggle}</span>
            </button>

            <button
              type="button"
              className="btn btn-secondary btn-sm"
              onClick={() => setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'))}
              aria-label="Toggle color theme"
            >
              {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            </button>
          </div>
        </div>

        <div className="top-bar-auth">
          <AuthBar
            t={t}
            user={user}
            onAuthChange={(u) => {
              setUser(u);
              if (u) refreshJobs();
              else setJobs([]);
            }}
          />
        </div>
      </header>

      <main className="main-grid">
        <div className="primary-col">
          <PlaceSearch t={t} onSelectLocation={handleSelectLocation} />
          <MapCanvas
            t={t}
            mode={mode}
            coords={coords}
            halfWidthM={halfWidthM}
            flyTo={flyTo}
            onModeChange={handleModeChange}
            onCoordsChange={setCoords}
            onHalfWidthChange={setHalfWidthM}
          />
          <CuratedMaps t={t} lang={lang} items={curated} onSelectPreset={handleSelectPreset} />
        </div>

        <aside className="secondary-col">
          <BuildOptions
            t={t}
            mapName={mapName}
            options={options}
            canSubmit={canSubmit}
            isSignedIn={Boolean(user)}
            geometryValid={geometryValid}
            submitting={submitting}
            submitError={submitError}
            onMapNameChange={setMapName}
            onOptionsChange={setOptions}
            onSubmit={handleSubmitBuild}
          />
          <JobStatusList
            t={t}
            jobs={jobs}
            isSignedIn={Boolean(user)}
            loading={jobsLoading}
            onRefresh={refreshJobs}
            onDownload={handleDownloadJob}
            onDelete={handleDeleteJob}
            onReport={(jobId) => {
              setReportJobId(jobId);
              setReportOpen(true);
            }}
          />
        </aside>
      </main>

      <ReportModal
        t={t}
        jobId={reportJobId}
        isOpen={reportOpen}
        onClose={() => setReportOpen(false)}
      />
    </div>
  );
};

export default App;
