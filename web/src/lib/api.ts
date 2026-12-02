import type { Coord } from './geometry';

export const API_BASE_URL =
  (import.meta as unknown as { env?: Record<string, string | undefined> }).env?.VITE_API_URL ||
  'http://localhost:8000';

const TOKEN_STORAGE_KEY = 'drivbd_auth_token';

export interface User {
  id: string;
  email: string;
  auth_provider: string;
  created_at?: string;
}

export interface BuildOptionsPayload {
  buildings: boolean;
  trees: boolean;
  guardrails: boolean;
  street_lights: boolean;
  utility_poles: boolean;
  road_markings: boolean;
}

export type JobMode = 'road' | 'area';
export type JobStatus = 'queued' | 'running' | 'retrying' | 'completed' | 'failed';
export type ReportCategory = 'roads' | 'terrain' | 'buildings' | 'wont_load' | 'other';

export interface JobGeometry {
  type: 'LineString' | 'Polygon';
  coordinates: Coord[] | Coord[][];
}

export interface Job {
  id: string;
  user_id: string;
  map_name: string;
  mode: JobMode;
  corridor_half_width_m: number;
  geometry_json: JobGeometry;
  options_json: BuildOptionsPayload;
  terrain_source: string;
  game_target: string;
  status: JobStatus;
  progress_step: string;
  retry_count: number;
  error_message?: string | null;
  zip_key?: string | null;
  zip_size_bytes?: number | null;
  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  expires_at?: string | null;
}

export interface CreateJobRequest {
  map_name: string;
  mode: JobMode;
  corridor_half_width_m: number;
  geometry: JobGeometry;
  options: BuildOptionsPayload;
  terrain_source: 'copernicus_glo30';
  game_target: 'beamng';
}

export interface CuratedMapItem {
  id: string;
  name: string;
  map_name: string;
  mode: JobMode;
  corridor_half_width_m: number;
  coordinates: Coord[];
  description_en: string;
  description_bn: string;
}

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token: string | null): void {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
}

async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = getStoredToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...init,
    headers,
  });

  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = (await res.json()) as {
        detail?: string | Array<{ msg?: string; loc?: Array<string | number> }>;
        message?: string;
      };
      if (typeof data.detail === 'string') {
        message = data.detail;
      } else if (Array.isArray(data.detail)) {
        message = data.detail
          .map((d) => {
            const loc = Array.isArray(d.loc) ? d.loc.slice(1).join('.') : '';
            return loc ? `${loc}: ${d.msg ?? 'Invalid value'}` : (d.msg ?? 'Validation error');
          })
          .join('; ');
      } else if (data.message) {
        message = data.message;
      }
    } catch {
      // Ignore parse errors
    }
    throw new Error(message);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export async function requestMagicLink(
  email: string,
): Promise<{ message: string; dev_token?: string }> {
  return apiFetch('/auth/magic-link', {
    method: 'POST',
    body: JSON.stringify({ email }),
  });
}

export async function verifyMagicLink(
  token: string,
): Promise<{ access_token: string; user: User }> {
  const data = await apiFetch<{ access_token: string; user: User }>('/auth/verify', {
    method: 'POST',
    body: JSON.stringify({ token }),
  });
  setStoredToken(data.access_token);
  return data;
}

export async function googleSignIn(
  idToken: string,
): Promise<{ access_token: string; user: User }> {
  const data = await apiFetch<{ access_token: string; user: User }>('/auth/google', {
    method: 'POST',
    body: JSON.stringify({ id_token: idToken }),
  });
  setStoredToken(data.access_token);
  return data;
}

export async function getMe(): Promise<User> {
  return apiFetch<User>('/me');
}

export async function deleteMe(): Promise<void> {
  await apiFetch<void>('/me', { method: 'DELETE' });
  setStoredToken(null);
}

export async function createJob(payload: CreateJobRequest): Promise<Job> {
  return apiFetch<Job>('/jobs', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export async function listJobs(): Promise<Job[]> {
  const data = await apiFetch<Job[] | { jobs?: Job[] }>('/jobs');
  return Array.isArray(data) ? data : (data.jobs ?? []);
}

export async function getJob(id: string): Promise<Job> {
  return apiFetch<Job>(`/jobs/${id}`);
}

export async function deleteJob(id: string): Promise<void> {
  await apiFetch<void>(`/jobs/${id}`, { method: 'DELETE' });
}

export function getJobDownloadUrl(id: string): string {
  return `${API_BASE_URL}/jobs/${id}/download`;
}

export async function downloadJobZip(id: string, mapName: string): Promise<void> {
  const token = getStoredToken();
  const meta = await apiFetch<{ download_url: string }>(`/jobs/${id}/download`);
  const isRemote = meta.download_url.startsWith('http');
  const targetUrl = isRemote ? meta.download_url : `${API_BASE_URL}/jobs/${id}/file`;
  const res = await fetch(targetUrl, {
    headers: !isRemote && token ? { Authorization: `Bearer ${token}` } : undefined,
  });
  if (!res.ok) {
    throw new Error(`Download failed (${res.status})`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `${mapName}.zip`;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export async function submitReport(payload: {
  job_id?: string;
  category: ReportCategory;
  description: string;
  files: File[];
}): Promise<{ id: string }> {
  const form = new FormData();
  if (payload.job_id) {
    form.append('job_id', payload.job_id);
  }
  form.append('category', payload.category);
  form.append('description', payload.description);
  payload.files.slice(0, 4).forEach((file) => {
    form.append('screenshots', file);
  });

  return apiFetch<{ id: string }>('/reports', {
    method: 'POST',
    body: form,
  });
}

export async function listCurated(): Promise<CuratedMapItem[]> {
  const data = await apiFetch<
    | CuratedMapItem[]
    | {
        maps?: Array<{
          id: string;
          name: string;
          map_name: string;
          mode: JobMode;
          corridor_half_width_m: number;
          description?: string;
          description_en?: string;
          description_bn?: string;
          coordinates?: Coord[];
          geometry?: { type?: string; coordinates?: Coord[] | Coord[][] };
        }>;
      }
  >('/curated');
  if (Array.isArray(data)) return data;
  return (data.maps ?? []).map((item) => {
    let coords: Coord[] = item.coordinates ?? [];
    if (coords.length === 0 && item.geometry?.coordinates) {
      coords =
        item.geometry.type === 'Polygon'
          ? ((item.geometry.coordinates as Coord[][])[0] ?? [])
          : (item.geometry.coordinates as Coord[]);
    }
    return {
      id: item.id,
      name: item.name,
      map_name: item.map_name,
      mode: item.mode,
      corridor_half_width_m: item.corridor_half_width_m,
      coordinates: coords,
      description_en: item.description_en ?? item.description ?? '',
      description_bn: item.description_bn ?? item.description ?? '',
    };
  });
}
